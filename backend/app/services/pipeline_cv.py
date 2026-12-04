"""Pipeline de traitement d'un CV (tâche 5.6).

parsing -> anonymisation -> détection d'injection -> extraction -> évaluation -> verdict,
avec persistance à chaque étape clé (exigences 2.1, 2.6, 3.4, 5.6, 7.6, 7.7, 15.4, 16.4, 17.4).

- Un candidat est traité indépendamment des autres : ``process_candidat`` ne propage jamais
  d'exception (hors annulation) ; ``traiter_lot`` borne la concurrence (3) et isole les échecs.
- Le texte original est stocké à part ; seul le texte anonymisé est transmis au LLM.
- États : ``en_cours`` -> ``termine`` | ``a_traiter_manuellement`` | ``erreur``. Le candidat est
  visible (en_cours) dès sa création et son verdict apparaît dès la fin de SON traitement.
- Absence de clé API (``LLMApiKeyMissingError``) : ``a_traiter_manuellement`` + Alerte claire.
- Appels LLM : timeout 30 s, une seule relance (gérée par extracteur/évaluateur).
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable
from uuid import UUID

from sqlmodel import Session, select

from app.models.schemas import Alerte
from app.models.tables import Candidat, Critere
from app.services import anonymiseur, evaluateur_criteres, extracteur_cv, moteur_regles, parseur_cv
from app.services.llm_client import LLMApiKeyMissingError, LLMClient

logger = logging.getLogger(__name__)

TIMEOUT_LLM_S = 30.0
CONCURRENCE_MAX = 3

SessionFactory = Callable[[], AbstractContextManager[Session]]

ETAT_TERMINE = "termine"
ETAT_MANUEL = "a_traiter_manuellement"
ETAT_ERREUR = "erreur"

_MESSAGES_PARSING = {
    "empty": (
        "pdf_scanne_ou_vide",
        "Aucun texte extractible (PDF scanné ou document vide) : à traiter manuellement.",
    ),
    "corrupted": ("fichier_illisible", "Fichier corrompu ou illisible : à traiter manuellement."),
    "unsupported_type": (
        "fichier_non_supporte",
        "Type ou taille de fichier non supporté (PDF/DOCX ≤ 5 Mo) : à traiter manuellement.",
    ),
}


@dataclass
class CvATraiter:
    candidat_id: UUID
    fichier: bytes | None = None
    mime: str = ""


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


def _terminer(
    session_factory: SessionFactory,
    candidat_id: UUID,
    etat: str,
    alertes: list[Alerte],
    **champs: Any,
) -> str:
    with session_factory() as s:
        c = s.get(Candidat, candidat_id)
        if c is None:
            return etat
        c.etat_traitement = etat  # type: ignore[assignment]
        c.statut_traitement = "ok" if etat == ETAT_TERMINE else "a_traiter_manuellement"  # type: ignore[assignment]
        c.alertes = list(alertes)
        c.traite_le = _maintenant()
        for k, v in champs.items():
            setattr(c, k, v)
        s.add(c)
        s.commit()
    return etat


async def process_candidat(
    candidat_id: UUID,
    session_factory: SessionFactory,
    llm: LLMClient,
    *,
    fichier: bytes | None = None,
    mime: str = "",
) -> str:
    """Traite un candidat ; retourne son état final. Ne lève jamais (hors annulation).

    Si ``fichier`` est absent, le ``texte_original`` déjà stocké est utilisé (reprise).
    """
    alertes: list[Alerte] = []
    try:
        # 0. Chargement + passage en_cours
        with session_factory() as s:
            c = s.get(Candidat, candidat_id)
            if c is None:
                logger.warning("Candidat introuvable : %s", candidat_id)
                return ETAT_ERREUR
            c.etat_traitement = "en_cours"
            c.statut_traitement = "en_cours"
            s.add(c)
            s.commit()
            texte_original = c.texte_original
            criteres = list(s.exec(select(Critere).where(Critere.offre_id == c.offre_id)).all())
            for cr in criteres:
                s.expunge(cr)

        # 1. Parsing
        if fichier is not None:
            parse = await asyncio.to_thread(parseur_cv.parse, fichier, mime)
            if parse.status != "ok" or not parse.text:
                type_, msg = _MESSAGES_PARSING.get(
                    parse.status, ("fichier_illisible", "Fichier illisible : à traiter manuellement.")
                )
                alertes.append(Alerte(type=type_, message=msg, extrait=parse.reason))
                return _terminer(session_factory, candidat_id, ETAT_MANUEL, alertes)
            texte_original = parse.text
            if parse.truncated:
                alertes.append(
                    Alerte(
                        type="troncature",
                        message=(
                            f"CV tronqué à {parseur_cv.MAX_TEXT_CHARS} caractères : "
                            "la fin du document n'a pas été analysée."
                        ),
                    )
                )
        elif not texte_original.strip():
            alertes.append(
                Alerte(
                    type="pdf_scanne_ou_vide",
                    message="Aucun texte disponible pour ce CV : à traiter manuellement.",
                )
            )
            return _terminer(session_factory, candidat_id, ETAT_MANUEL, alertes)

        # 2. Anonymisation (l'original reste séparé, jamais transmis au LLM)
        texte_anonymise = await asyncio.to_thread(anonymiseur.anonymize, texte_original)
        with session_factory() as s:
            c = s.get(Candidat, candidat_id)
            c.texte_original = texte_original  # type: ignore[union-attr]
            c.texte_anonymise = texte_anonymise  # type: ignore[union-attr]
            c.nom_affiche = anonymiseur.extraire_nom(texte_original)  # type: ignore[union-attr]
            s.add(c)
            s.commit()

        if not criteres:
            alertes.append(
                Alerte(
                    type="aucun_critere",
                    message="Aucun critère validé pour cette offre : évaluation impossible.",
                )
            )
            return _terminer(session_factory, candidat_id, ETAT_MANUEL, alertes)

        # 3. Détection d'injection + extraction (l'alerte injection est produite par l'extracteur)
        try:
            extraction = await extracteur_cv.extract(texte_anonymise, llm, timeout=TIMEOUT_LLM_S)
        except LLMApiKeyMissingError:
            return _cle_absente(session_factory, candidat_id, alertes)
        alertes.extend(extraction.alertes)
        if extraction.statut_traitement != "ok" or extraction.profil is None:
            return _terminer(session_factory, candidat_id, ETAT_MANUEL, alertes)
        profil = extraction.profil

        # 4. Évaluation des critères
        try:
            evaluation = await evaluateur_criteres.evaluer(
                criteres, texte_anonymise, profil, llm, timeout=TIMEOUT_LLM_S
            )
        except LLMApiKeyMissingError:
            return _cle_absente(session_factory, candidat_id, alertes)
        alertes.extend(evaluation.alertes)

        # 5. Verdict (calcul pur) et persistance traçable
        verdict = moteur_regles.calcule_verdict(evaluation.entrees_moteur)
        return _terminer(
            session_factory,
            candidat_id,
            ETAT_TERMINE,
            alertes,
            profil_structure=profil,
            statuts_criteres=evaluation.statuts,
            verdict=verdict,
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - un candidat en échec ne doit jamais bloquer les autres
        logger.exception("Échec du traitement du candidat %s", candidat_id)
        alertes.append(
            Alerte(
                type="erreur_traitement",
                message="Erreur inattendue pendant le traitement : à traiter manuellement.",
                extrait=type(exc).__name__,
            )
        )
        try:
            return _terminer(session_factory, candidat_id, ETAT_ERREUR, alertes)
        except Exception:  # noqa: BLE001
            logger.exception("Impossible d'enregistrer l'échec du candidat %s", candidat_id)
            return ETAT_ERREUR


def _cle_absente(session_factory: SessionFactory, candidat_id: UUID, alertes: list[Alerte]) -> str:
    alertes.append(
        Alerte(
            type="cle_api_absente",
            message=(
                "Clé API Mistral (MISTRAL_API_KEY) absente : analyse automatique indisponible, "
                "à traiter manuellement."
            ),
        )
    )
    return _terminer(session_factory, candidat_id, ETAT_MANUEL, alertes)


async def traiter_lot(
    cvs: list[CvATraiter],
    session_factory: SessionFactory,
    llm: LLMClient,
    concurrence: int = CONCURRENCE_MAX,
) -> dict[UUID, str]:
    """Traite un lot en parallèle (concurrence bornée) ; chaque candidat est isolé des autres."""
    sem = asyncio.Semaphore(max(1, concurrence))

    async def un(cv: CvATraiter) -> tuple[UUID, str]:
        async with sem:
            try:
                etat = await process_candidat(
                    cv.candidat_id, session_factory, llm, fichier=cv.fichier, mime=cv.mime
                )
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                logger.exception("Échec isolé du candidat %s", cv.candidat_id)
                etat = ETAT_ERREUR
            return cv.candidat_id, etat

    resultats = await asyncio.gather(*(un(cv) for cv in cvs))
    return dict(resultats)
