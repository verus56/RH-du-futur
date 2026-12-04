"""Script_Seed : charge l'offre ORV-LOG-2611 et les 6 CV d'exemple (exigences 17.2, 17.3, 5.11).

Usage : ``python -m app.seed`` (ou ``docker compose --profile tools run --rm seed``).

- L'offre et ses critères validés sont définis en code : aucun appel LLM, donc la création de
  l'offre fonctionne sans clé API.
- Les CV passent par le pipeline réel (``traiter_lot``) avec le client Mistral. Sans
  ``MISTRAL_API_KEY``, les candidats sont créés et marqués « à traiter manuellement » avec
  l'alerte explicite ; définir la clé puis relancer le script traite ceux qui restent en attente.
- Idempotent : clé naturelle = (référence de l'offre, SHA-256 du fichier). Une relance ne crée
  aucun doublon et ne retraite pas les candidats déjà terminés.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID

from sqlmodel import Session, select

from app.db import create_db_and_tables, get_engine
from app.models.enums import CodeCritere, NiveauCritere
from app.models.tables import Candidat, Critere, Offre
from app.services.llm_client import LLMClient, MistralLLMClient
from app.services.pipeline_cv import ETAT_TERMINE, CvATraiter, SessionFactory, traiter_lot

logger = logging.getLogger(__name__)

SEED_DIR = Path(__file__).resolve().parent.parent / "seed_data"
REFERENCE_OFFRE = "ORV-LOG-2611"
TITRE_OFFRE = "Responsable d'entrepôt logistique (H/F) — Groupe Orvane"
MIME_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

E, I, A = NiveauCritere.ELIMINATOIRE, NiveauCritere.IMPORTANT, NiveauCritere.APPRECIE

# (libellé, niveau, code, description) : critères validés de l'offre (notes de call du recruteur)
CRITERES_SEED: list[tuple[str, NiveauCritere, CodeCritere, str]] = [
    (
        "Management d'équipes logistiques",
        E,
        CodeCritere.MANAGEMENT,
        "5 ans minimum en management d'équipes logistiques de plus de 30 personnes.",
    ),
    (
        "Maîtrise opérationnelle d'un WMS",
        E,
        CodeCritere.WMS,
        "Maîtrise opérationnelle d'un WMS (SAP EWM, Manhattan ou équivalent).",
    ),
    ("Français courant", E, CodeCritere.FRANCAIS, "Français courant indispensable."),
    (
        "Anglais professionnel",
        I,
        CodeCritere.ANGLAIS,
        "Anglais professionnel (échanges avec des prestataires européens).",
    ),
    (
        "Formation Bac+3 en logistique",
        I,
        CodeCritere.FORMATION,
        "Bac+3 minimum en logistique, ou expérience équivalente.",
    ),
    (
        "Disponibilité horaires décalés",
        I,
        CodeCritere.DISPONIBILITE,
        "Horaires décalés ponctuels lors des pics d'activité ; prise de poste dès que possible.",
    ),
    (
        "Culture sécurité (CACES apprécié)",
        A,
        CodeCritere.SECURITE,
        "Culture sécurité démontrée ; CACES apprécié.",
    ),
]


@dataclass
class CandidatSeed:
    nom_fichier: str
    candidat_id: UUID
    cree: bool
    etat: str
    verdict: str | None = None
    motif: str | None = None
    alertes: list[str] = field(default_factory=list)
    traite_cette_fois: bool = False


@dataclass
class SeedReport:
    offre_id: UUID
    offre_creee: bool
    candidats: list[CandidatSeed]

    @property
    def chemin(self) -> str:
        return f"/offres/{self.offre_id}"


def empreinte(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _assurer_offre(session: Session, annonce: str) -> tuple[Offre, bool]:
    from datetime import datetime, timezone

    offre = session.exec(select(Offre).where(Offre.reference == REFERENCE_OFFRE).order_by(Offre.cree_le)  # type: ignore[arg-type]
    ).first()
    if offre is not None:
        return offre, False
    offre = Offre(
        texte_annonce=annonce,
        titre=TITRE_OFFRE,
        reference=REFERENCE_OFFRE,
        criteres_valides=True,
        criteres_valides_le=datetime.now(timezone.utc),
    )
    session.add(offre)
    session.flush()
    for libelle, niveau, code, description in CRITERES_SEED:
        session.add(
            Critere(
                offre_id=offre.id,
                libelle=libelle,
                niveau=niveau,
                description=description,
                code=code,
            )
        )
    session.commit()
    session.refresh(offre)
    return offre, True


async def seed(
    session_factory: SessionFactory,
    llm: LLMClient,
    data_dir: Path = SEED_DIR,
) -> SeedReport:
    annonce = (data_dir / f"annonce_{REFERENCE_OFFRE}.txt").read_text(encoding="utf-8")
    fichiers = sorted((data_dir / "cvs").glob("*.docx"))

    with session_factory() as s:
        offre, offre_creee = _assurer_offre(s, annonce)
        offre_id = offre.id

    a_traiter: list[CvATraiter] = []
    crees: dict[UUID, bool] = {}
    noms: dict[UUID, str] = {}
    for chemin in fichiers:
        data = chemin.read_bytes()
        sha = empreinte(data)
        with session_factory() as s:
            c = s.exec(
                select(Candidat).where(
                    Candidat.offre_id == offre_id, Candidat.empreinte_fichier == sha
                )
            ).first()
            cree = c is None
            if c is None:
                c = Candidat(offre_id=offre_id, nom_fichier=chemin.name, empreinte_fichier=sha)
                s.add(c)
                s.commit()
                s.refresh(c)
            cid, etat = c.id, c.etat_traitement
        crees[cid] = cree
        noms[cid] = chemin.name
        if etat != ETAT_TERMINE:  # nouveau, en attente de clé API, ou en erreur : (re)traiter
            a_traiter.append(CvATraiter(candidat_id=cid, fichier=data, mime=MIME_DOCX))

    if a_traiter:
        await traiter_lot(a_traiter, session_factory, llm)
    traites = {cv.candidat_id for cv in a_traiter}

    resultats: list[CandidatSeed] = []
    with session_factory() as s:
        for cid, nom in noms.items():
            c = s.get(Candidat, cid)
            assert c is not None
            resultats.append(
                CandidatSeed(
                    nom_fichier=nom,
                    candidat_id=cid,
                    cree=crees[cid],
                    etat=c.etat_traitement,
                    verdict=c.verdict.verdict if c.verdict else None,
                    motif=c.verdict.motif_principal if c.verdict else None,
                    alertes=[a.message for a in c.alertes],
                    traite_cette_fois=cid in traites,
                )
            )
    return SeedReport(offre_id=offre_id, offre_creee=offre_creee, candidats=resultats)


def afficher(rapport: SeedReport) -> None:
    print(f"Offre {REFERENCE_OFFRE} : {'créée' if rapport.offre_creee else 'déjà présente'}")
    print(f"  id    : {rapport.offre_id}")
    print(f"  URL   : {rapport.chemin}")
    print("Candidats :")
    for c in rapport.candidats:
        action = "créé" if c.cree else "existant"
        action += ", traité" if c.traite_cette_fois else ", inchangé"
        verdict = c.verdict or "(pas de verdict)"
        print(f"  - {c.nom_fichier} [{action}] état={c.etat} verdict={verdict}")
        if c.motif:
            print(f"      motif : {c.motif}")
        for msg in c.alertes:
            print(f"      alerte : {msg}")
    if any(c.etat != ETAT_TERMINE for c in rapport.candidats):
        print(
            "\nCertains candidats ne sont pas traités. Si MISTRAL_API_KEY est absente, "
            "renseignez-la dans .env puis relancez le seed : seuls les candidats en attente "
            "seront traités."
        )


def main() -> None:
    import sys

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    logging.basicConfig(level=logging.WARNING)
    create_db_and_tables()
    engine = get_engine()
    rapport = asyncio.run(seed(lambda: Session(engine), MistralLLMClient()))
    afficher(rapport)


if __name__ == "__main__":
    main()
