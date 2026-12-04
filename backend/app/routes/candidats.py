"""Routes des candidats (exigences 2.1-2.3, 2.5, 2.6, 7.2, 7.4-7.6, 12.6, 15.7).

- Upload multi-fichiers : un Candidat par fichier accepté (état ``en_cours``), traitement en
  tâche de fond (``traiter_lot``) ; chaque fichier rejeté est signalé dans la réponse sans
  bloquer les autres.
- Les critères utilisés sont ceux de l'offre au moment du traitement (les ids changent à chaque
  PUT des critères : limitation documentée).
- Suppression RGPD en cascade : candidat, échanges (transcriptions), actions, messages.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlmodel import Session, select

from app.db import get_engine, get_session
from app.kanban import EtatKanban, colonne_de, sous_groupe_de, statut_evaluation_attendu
from app.models.schemas import (
    Alerte,
    EvaluationContenu,
    ProfilStructure,
    ReponseStructuree,
    StatutCritereResultat,
    VerdictResult,
)
from app.models.tables import (
    ActionRecruteur,
    Candidat,
    Critere,
    EchangeEntretien,
    Evaluation,
    JournalTour,
    MessageCandidat,
    Offre,
)
from app.services import parseur_cv
from app.services.anonymiseur import extraire_nom, nom_depuis_fichier
from app.services.llm_client import LLMClient, get_llm_client
from app.services.service_entretien import TOKEN_VALIDITE_JOURS
from app.services.pipeline_cv import ETAT_MANUEL, CvATraiter, traiter_lot

router = APIRouter(tags=["candidats"])

DELAI_REPONSE_JOURS = 7
MSG_FORMATS = "Format non accepté : seuls les fichiers PDF et DOCX sont acceptés."
MSG_TAILLE = "Fichier trop volumineux : la taille maximale est de 5 Mo."
MSG_CORROMPU = "Fichier corrompu, illisible ou protégé par mot de passe."
MSG_SCANNE = "Aucun texte extractible : ce fichier est probablement scanné. À traiter manuellement."

SessionFactory = Callable[[], AbstractContextManager[Session]]


def get_session_factory() -> SessionFactory:
    """Fabrique de sessions pour les tâches de fond (surchargeable dans les tests)."""
    engine = get_engine()
    return lambda: Session(engine)


# --------------------------------------------------------------------------- schémas


class FichierAccepte(BaseModel):
    nom_fichier: str
    candidat_id: UUID
    etat_traitement: str


class FichierRejete(BaseModel):
    nom_fichier: str
    code: Literal["type_non_supporte", "trop_volumineux", "corrompu"]
    message: str


class UploadResultat(BaseModel):
    acceptes: list[FichierAccepte]
    rejetes: list[FichierRejete]


class Decision(BaseModel):
    """Décision du Recruteur = dernière action enregistrée (le Verdict reste une suggestion)."""

    type: Literal["inviter", "refuser", "attente"] | None = None
    date: datetime | None = None
    # null | « en_attente » (brouillon / refus à confirmer) | « envoyé (simulé) »
    message_statut: Literal["en_attente", "envoyé (simulé)"] | None = None
    date_message: datetime | None = None


class CandidatResume(BaseModel):
    id: UUID
    # Nom à afficher au recruteur : nom lu dans le CV, sinon nom de fichier nettoyé (additif)
    nom: str | None = None
    nom_affiche: str | None = None
    nom_fichier: str | None
    depose_le: datetime
    etat_traitement: str
    verdict: str | None
    groupe: Literal["a_rencontrer", "a_examiner", "non_retenu"] | None
    motif_principal: str | None
    etat_pre_entretien: Literal["non_invite", "invite", "en_cours", "termine"]
    nb_alertes: int
    reponse_en_retard: bool
    refus_en_attente: bool = False  # refus généré mais pas encore confirmé (9.7)
    decision: Decision = Decision()
    # --- Tableau_Kanban (exigences 21-25) : champs additifs, calculés ou lus en base (aucun LLM)
    colonne: Literal["tri", "entretien", "decision"] = "tri"
    sous_groupe: str | None = None
    selection_entretien_le: datetime | None = None
    invitation_le: datetime | None = None  # dérivée : expiration du lien - durée de validité
    lien_expire_le: datetime | None = None
    # Chemin « /entretien/{jeton} » : uniquement pour un candidat sélectionné, dans la colonne Entretien
    lien_pre_entretien: str | None = None
    pre_entretien: Literal["non_commence", "en_cours", "cloture"] = "non_commence"
    statut_evaluation: Literal["en_cours", "termine", "echec", "non_applicable"] | None = None
    # Score de l'évaluation : champs séparés du Verdict (distinct, jamais mélangé)
    score_global: int | None = None
    niveau_confiance: Literal["faible", "moyen", "eleve"] | None = None
    recommandation: Literal["accepter", "refuser", "approfondir"] | None = None
    decision_finale: Literal["accepter", "refuser"] | None = None
    decision_finale_le: datetime | None = None
    decision_finale_message_statut: Literal["en_attente", "envoyé (simulé)"] | None = None


class ListeCandidats(BaseModel):
    candidats: list[CandidatResume]
    total: int
    # par groupe (totaux) + « sans_verdict » + par décision : a_decider, invites, refuses, en_attente
    compteurs: dict[str, int]
    # Kanban : totaux par colonne et par sous-groupe (clé « colonne.sous_groupe »), hors filtres
    compteurs_colonnes: dict[str, int] = {}
    compteurs_sous_groupes: dict[str, int] = {}


class EchangeSortie(BaseModel):
    question_id: str
    transcript: str
    input_mode: str
    langue_detectee: str | None
    horodatage: datetime


class ActionSortie(BaseModel):
    id: UUID
    type: str
    date: datetime


class MessageSortie(BaseModel):
    id: UUID
    contenu: str
    statut: str
    date_envoi: datetime | None
    # « accepter », « refuser », « inviter » (mail d'invitation) ou null (message ordinaire)
    type_decision: str | None = None


class CandidatDetail(CandidatResume):
    offre_id: UUID
    traite_le: datetime | None
    regles_appliquees: list[str]
    verdict_calcule_le: datetime | None
    profil_structure: ProfilStructure | None
    statuts_criteres: list[StatutCritereResultat]
    criteres: dict[UUID, str]  # critere_id -> libellé (pour afficher les statuts)
    alertes: list[Alerte]
    texte_original: str
    texte_anonymise: str
    echanges: list[EchangeSortie]
    reponses_structurees: list[ReponseStructuree] = []  # réponses typées du pré-entretien
    actions: list[ActionSortie]
    messages: list[MessageSortie]
    evaluation: EvaluationContenu | None = None  # contenu complet de l'Évaluation_Finale
    # Métadonnées additives de l'Évaluation_Finale (affichage, 24.1)
    evaluation_modele: str | None = None
    evaluation_calculee_le: datetime | None = None
    evaluation_motif_echec: str | None = None
    evaluation_version_precedente: EvaluationContenu | None = None


# --------------------------------------------------------------------------- helpers


def renseigner_nom_paresseux(session: Session, c: Candidat) -> None:
    """Calcule et persiste ``nom_affiche`` à la lecture s'il manque (base non migrée, ancien serveur).

    Déterministe, sans LLM ; un nom déjà renseigné n'est jamais modifié ; échec silencieux.
    """
    if c.nom_affiche is not None or not c.texte_original:
        return
    nom = extraire_nom(c.texte_original)
    if not nom:
        return
    try:
        c.nom_affiche = nom
        session.add(c)
        session.commit()
        session.refresh(c)
    except Exception:  # noqa: BLE001 - l'affichage ne doit jamais échouer pour un nom
        session.rollback()


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _en_retard(c: Candidat, nb_envoyes: int, maintenant: datetime) -> bool:
    if nb_envoyes > 0:
        return False
    return maintenant - _aware(c.depose_le) >= timedelta(days=DELAI_REPONSE_JOURS)


def _etat_pre_entretien(c: Candidat, nb_echanges: int, nb_questions_ok: bool = True) -> str:
    if (c.etat_entretien or {}).get("clos"):
        return "termine"
    if nb_echanges > 0:
        return "en_cours"
    if c.token_entretien:
        return "invite"
    return "non_invite"


def calculer_decision(session: Session, candidat_id: UUID) -> Decision:
    """Décision courante : la dernière action gagne (le Recruteur peut changer d'avis)."""
    action = session.exec(
        select(ActionRecruteur)
        .where(
            ActionRecruteur.candidat_id == candidat_id,
            ActionRecruteur.type.in_(("inviter", "refuser", "attente")),  # type: ignore[attr-defined]
        )
        .order_by(ActionRecruteur.date.desc())  # type: ignore[attr-defined]
    ).first()
    if action is None:
        return Decision()
    statut: Literal["en_attente", "envoyé (simulé)"] | None = None
    date_message: datetime | None = None
    if action.type != "attente":
        messages = [
            m for m in session.exec(
                select(MessageCandidat).where(MessageCandidat.candidat_id == candidat_id)
            ).all()
            if m.type_decision != "inviter"  # le mail d'invitation ne fait pas partie de la décision
        ]
        if any(m.statut != "envoyé (simulé)" for m in messages):
            statut = "en_attente"  # brouillon d'invitation ou refus à confirmer
        else:
            envoyes = [
                m for m in messages
                if m.date_envoi is not None and _aware(m.date_envoi) >= _aware(action.date)
            ]
            if envoyes:
                statut = "envoyé (simulé)"
                date_message = max(_aware(m.date_envoi) for m in envoyes if m.date_envoi)
    return Decision(
        type=action.type, date=action.date, message_statut=statut, date_message=date_message
    )


_STATUTS_EVAL = {
    "en_cours": "en_cours", "termine": "termine", "terminé": "termine", "echec": "echec",
    "échec": "echec", "non_applicable": "non_applicable", "non applicable": "non_applicable",
}


def _lire_evaluation(session: Session, candidat_id: UUID) -> Evaluation | None:
    return session.exec(select(Evaluation).where(Evaluation.candidat_id == candidat_id)).first()


def _champs_kanban(session: Session, c: Candidat, nb_echanges: int) -> dict:
    """Champs Kanban : calcul pur (kanban.py) + lecture de l'Évaluation en base, sans LLM."""
    v = c.verdict
    etat = EtatKanban(
        verdict=v.verdict if v else None,
        etat_traitement=c.etat_traitement,
        selection_entretien_le=c.selection_entretien_le,
        entretien_termine_le=c.entretien_termine_le,
        decision_finale=c.decision_finale,
        entretien_demarre=nb_echanges > 0,
    )
    ev = _lire_evaluation(session, c.id)
    statut_ev = statut_evaluation_attendu(etat)
    if statut_ev is None and ev is not None:
        statut_ev = _STATUTS_EVAL.get(ev.statut)
    contenu = ev.contenu if ev is not None else None
    if (c.etat_entretien or {}).get("clos") or c.entretien_termine_le is not None:
        pre = "cloture"
    elif nb_echanges > 0:
        pre = "en_cours"
    else:
        pre = "non_commence"
    msg_statut = None
    if c.decision_finale_message_id is not None:
        m = session.get(MessageCandidat, c.decision_finale_message_id)
        if m is not None:
            msg_statut = "envoyé (simulé)" if m.statut == "envoyé (simulé)" else "en_attente"
    return {
        "colonne": colonne_de(etat),
        "sous_groupe": sous_groupe_de(etat),
        "selection_entretien_le": c.selection_entretien_le,
        "invitation_le": (
            c.token_expire_le - timedelta(days=TOKEN_VALIDITE_JOURS)
            if c.token_entretien and c.token_expire_le else None
        ),
        "lien_expire_le": c.token_expire_le if c.token_entretien else None,
        "lien_pre_entretien": (
            f"/entretien/{c.token_entretien}"
            if c.token_entretien and c.selection_entretien_le is not None
            and colonne_de(etat) == "entretien" else None
        ),
        "pre_entretien": pre,
        "statut_evaluation": statut_ev,
        "score_global": contenu.score_global if contenu else None,
        "niveau_confiance": contenu.niveau_confiance if contenu else None,
        "recommandation": contenu.recommandation.valeur if contenu else None,
        "decision_finale": c.decision_finale,
        "decision_finale_le": c.decision_finale_le,
        "decision_finale_message_statut": msg_statut,
    }


def _resume(session: Session, c: Candidat, maintenant: datetime) -> CandidatResume:
    renseigner_nom_paresseux(session, c)
    nb_echanges = len(
        session.exec(select(EchangeEntretien.id).where(EchangeEntretien.candidat_id == c.id)).all()
    )
    nb_envoyes = len(
        session.exec(
            select(MessageCandidat.id).where(
                MessageCandidat.candidat_id == c.id, MessageCandidat.statut == "envoyé (simulé)"
            )
        ).all()
    )
    retard = _en_retard(c, nb_envoyes, maintenant)
    v = c.verdict
    return CandidatResume(
        id=c.id,
        nom=c.nom_affiche or nom_depuis_fichier(c.nom_fichier),
        nom_affiche=c.nom_affiche,
        nom_fichier=c.nom_fichier,
        depose_le=c.depose_le,
        etat_traitement=c.etat_traitement,
        verdict=v.verdict if v else None,
        groupe=v.verdict if v else None,
        motif_principal=v.motif_principal if v else None,
        etat_pre_entretien=_etat_pre_entretien(c, nb_echanges),  # type: ignore[arg-type]
        nb_alertes=len(c.alertes) + (1 if retard else 0),
        reponse_en_retard=retard,
        decision=calculer_decision(session, c.id),
        **_champs_kanban(session, c, nb_echanges),
        refus_en_attente=session.exec(
            select(MessageCandidat.id).where(
                MessageCandidat.candidat_id == c.id, MessageCandidat.statut == "en_attente"
            )
        ).first() is not None,
    )


def _offre_ou_404(session: Session, offre_id: UUID) -> Offre:
    offre = session.get(Offre, offre_id)
    if offre is None:
        raise HTTPException(status_code=404, detail="Offre introuvable.")
    return offre


def _candidat_ou_404(session: Session, candidat_id: UUID) -> Candidat:
    c = session.get(Candidat, candidat_id)
    if c is None:
        raise HTTPException(status_code=404, detail="Candidat introuvable.")
    return c


async def _lire_borne(f: UploadFile) -> bytes:
    """Lit au plus MAX+1 octets : suffisant pour détecter un dépassement sans tout charger."""
    return await f.read(parseur_cv.MAX_FILE_BYTES + 1)


# --------------------------------------------------------------------------- routes


@router.post("/api/offres/{offre_id}/candidats", response_model=UploadResultat, status_code=202)
async def deposer_cvs(
    offre_id: UUID,
    background: BackgroundTasks,
    fichiers: list[UploadFile] = File(default=[]),
    files: list[UploadFile] = File(default=[]),  # alias accepté pour les clients en anglais
    session: Session = Depends(get_session),
    llm: LLMClient = Depends(get_llm_client),
    session_factory: SessionFactory = Depends(get_session_factory),
) -> UploadResultat:
    """Dépose un ou plusieurs CV (PDF ou DOCX, 5 Mo maximum chacun). Le traitement se fait en arrière-plan, fichier par fichier."""
    offre = _offre_ou_404(session, offre_id)
    fichiers = [*fichiers, *files]
    if not fichiers:
        raise HTTPException(status_code=400, detail="Aucun fichier reçu.")
    if not offre.criteres_valides:
        raise HTTPException(
            status_code=409,
            detail="Les critères de l'offre doivent être validés avant de déposer des CV.",
        )

    acceptes: list[FichierAccepte] = []
    rejetes: list[FichierRejete] = []
    a_traiter: list[CvATraiter] = []

    for f in fichiers:
        nom = f.filename or "sans_nom"
        try:
            data = await _lire_borne(f)
        except Exception:  # noqa: BLE001 - un fichier illisible ne bloque pas les autres
            rejetes.append(FichierRejete(nom_fichier=nom, code="corrompu", message=MSG_CORROMPU))
            continue
        if len(data) > parseur_cv.MAX_FILE_BYTES:
            rejetes.append(FichierRejete(nom_fichier=nom, code="trop_volumineux", message=MSG_TAILLE))
            continue
        kind = parseur_cv.detect_type(data)
        if kind is None and not data[:5] == b"%PDF-" and not data[:2] == b"PK":
            rejetes.append(FichierRejete(nom_fichier=nom, code="type_non_supporte", message=MSG_FORMATS))
            continue
        resultat = await asyncio.to_thread(parseur_cv.parse, data, f.content_type or "")
        if resultat.status == "unsupported_type":
            code, msg = (
                ("trop_volumineux", MSG_TAILLE)
                if resultat.reason == "too_large"
                else ("type_non_supporte", MSG_FORMATS)
            )
            rejetes.append(FichierRejete(nom_fichier=nom, code=code, message=msg))  # type: ignore[arg-type]
            continue
        if resultat.status == "corrupted":
            rejetes.append(FichierRejete(nom_fichier=nom, code="corrompu", message=MSG_CORROMPU))
            continue

        c = Candidat(offre_id=offre_id, nom_fichier=nom)
        if resultat.status == "empty":
            # Accepté mais à traiter manuellement (probablement scanné) : pas de traitement LLM.
            c.etat_traitement = ETAT_MANUEL  # type: ignore[assignment]
            c.statut_traitement = "a_traiter_manuellement"
            c.traite_le = datetime.now(timezone.utc)
            c.alertes = [Alerte(type="pdf_scanne_ou_vide", message=MSG_SCANNE)]
            session.add(c)
            session.commit()
            session.refresh(c)
        else:
            session.add(c)
            session.commit()
            session.refresh(c)
            a_traiter.append(CvATraiter(candidat_id=c.id, fichier=data, mime=f.content_type or ""))
        acceptes.append(
            FichierAccepte(nom_fichier=nom, candidat_id=c.id, etat_traitement=c.etat_traitement)
        )

    if a_traiter:
        background.add_task(traiter_lot, a_traiter, session_factory, llm)
    return UploadResultat(acceptes=acceptes, rejetes=rejetes)


@router.get("/api/offres/{offre_id}/candidats", response_model=ListeCandidats)
def lister_candidats(
    offre_id: UUID,
    verdict: Literal["a_rencontrer", "a_examiner", "non_retenu"] | None = None,
    etat: Literal["en_cours", "termine", "a_traiter_manuellement", "erreur"] | None = None,
    avec_alertes: bool | None = None,
    en_retard: bool | None = None,
    decision: Literal["inviter", "refuser", "attente", "aucune"] | None = None,
    colonne: Literal["tri", "entretien", "decision"] | None = None,
    sous_groupe: str | None = None,
    session: Session = Depends(get_session),
) -> ListeCandidats:
    """Liste les candidats d'une offre pour le tableau Kanban, avec filtres optionnels."""
    _offre_ou_404(session, offre_id)
    maintenant = datetime.now(timezone.utc)
    cands = session.exec(
        select(Candidat).where(Candidat.offre_id == offre_id).order_by(Candidat.depose_le)
    ).all()
    resumes = [_resume(session, c, maintenant) for c in cands]
    compteurs = {"a_rencontrer": 0, "a_examiner": 0, "non_retenu": 0, "sans_verdict": 0}
    compteurs.update({"a_decider": 0, "invites": 0, "refuses": 0, "en_attente": 0})
    compteurs_colonnes = {"tri": 0, "entretien": 0, "decision": 0}
    compteurs_sg: dict[str, int] = {}
    for r in resumes:
        compteurs_colonnes[r.colonne] += 1
        if r.sous_groupe:
            cle = f"{r.colonne}.{r.sous_groupe}"
            compteurs_sg[cle] = compteurs_sg.get(cle, 0) + 1
        compteurs[r.groupe or "sans_verdict"] += 1
        t = r.decision.type
        if t == "inviter":
            compteurs["invites"] += 1
        elif t == "refuser":
            compteurs["refuses"] += 1
        elif t == "attente":
            compteurs["en_attente"] += 1
        elif r.groupe is not None:
            compteurs["a_decider"] += 1
    filtres = [
        r
        for r in resumes
        if (verdict is None or r.verdict == verdict)
        and (etat is None or r.etat_traitement == etat)
        and (avec_alertes is None or (r.nb_alertes > 0) == avec_alertes)
        and (en_retard is None or r.reponse_en_retard == en_retard)
        and (decision is None or (r.decision.type or "aucune") == decision)
        and (colonne is None or r.colonne == colonne)
        and (sous_groupe is None or r.sous_groupe == sous_groupe)
    ]
    return ListeCandidats(
        candidats=filtres, total=len(filtres), compteurs=compteurs,
        compteurs_colonnes=compteurs_colonnes, compteurs_sous_groupes=compteurs_sg,
    )


@router.get("/api/candidats/{candidat_id}", response_model=CandidatDetail)
def lire_candidat(candidat_id: UUID, session: Session = Depends(get_session)) -> CandidatDetail:
    """Renvoie la fiche complète d'un candidat : verdict, citations, échanges, évaluation et messages."""
    c = _candidat_ou_404(session, candidat_id)
    resume = _resume(session, c, datetime.now(timezone.utc))
    echanges = session.exec(
        select(EchangeEntretien)
        .where(EchangeEntretien.candidat_id == c.id)
        .order_by(EchangeEntretien.horodatage)
    ).all()
    actions = session.exec(
        select(ActionRecruteur).where(ActionRecruteur.candidat_id == c.id).order_by(ActionRecruteur.date)
    ).all()
    messages = session.exec(select(MessageCandidat).where(MessageCandidat.candidat_id == c.id)).all()
    criteres = session.exec(select(Critere).where(Critere.offre_id == c.offre_id)).all()
    alertes = list(c.alertes)
    if resume.reponse_en_retard:
        alertes.append(
            Alerte(
                type="reponse_en_retard",
                message=(
                    f"Aucune réponse envoyée au candidat {DELAI_REPONSE_JOURS} jours "
                    "après le dépôt de son CV."
                ),
            )
        )
    v: VerdictResult | None = c.verdict
    ev = _lire_evaluation(session, c.id)
    return CandidatDetail(
        evaluation=ev.contenu if ev else None,
        evaluation_modele=ev.modele if ev else None,
        evaluation_calculee_le=ev.calculee_le if ev else None,
        evaluation_motif_echec=ev.motif_echec if ev else None,
        evaluation_version_precedente=ev.version_precedente if ev else None,
        **resume.model_dump(),
        offre_id=c.offre_id,
        traite_le=c.traite_le,
        regles_appliquees=list(v.regles_appliquees) if v else [],
        verdict_calcule_le=v.calcule_le if v else None,
        profil_structure=c.profil_structure,
        statuts_criteres=list(c.statuts_criteres),
        criteres={cr.id: cr.libelle for cr in criteres},
        alertes=alertes,
        texte_original=c.texte_original,
        texte_anonymise=c.texte_anonymise,
        reponses_structurees=list(c.reponses_structurees),
        echanges=[
            EchangeSortie(
                question_id=e.question_id,
                transcript=e.transcript,
                input_mode=e.input_mode,
                langue_detectee=e.langue_detectee,
                horodatage=e.horodatage,
            )
            for e in echanges
        ],
        actions=[ActionSortie(id=a.id, type=a.type, date=a.date) for a in actions],
        messages=[
            MessageSortie(id=m.id, contenu=m.contenu, statut=m.statut, date_envoi=m.date_envoi,
                      type_decision=m.type_decision)
            for m in messages
        ],
    )


@router.delete("/api/candidats/{candidat_id}", status_code=204)
def supprimer_candidat(candidat_id: UUID, session: Session = Depends(get_session)) -> None:
    """Supprime un candidat et ses données (CV, profil, messages, réponses), conformément au RGPD."""
    c = _candidat_ou_404(session, candidat_id)
    # Toutes les tables qui contiennent des données du candidat (réponses, journal, évaluation, messages).
    for table in (EchangeEntretien, JournalTour, ActionRecruteur, MessageCandidat, Evaluation):
        for ligne in session.exec(select(table).where(table.candidat_id == candidat_id)).all():
            session.delete(ligne)
    session.delete(c)
    session.commit()
