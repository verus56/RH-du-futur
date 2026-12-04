"""Routes des offres (exigences 1.1, 1.3, 1.4, 1.6)."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlmodel import Session, select

from app.db import get_session
from app.models.enums import CodeCritere, NiveauCritere
from app.models.tables import Critere, Offre
from app.services.extracteur_offre import (
    ExtracteurOffre,
    deriver_titre,
    ExtractionOffreEchecError,
    OffreInexploitableError,
)
from app.services.llm_client import LLMClient, get_llm_client
from app.services.parseur_cv import MAX_FILE_BYTES, parse

router = APIRouter(prefix="/api/offres", tags=["offres"])

MSG_IMPORT = {
    "too_large": "Fichier trop volumineux : la taille maximale est de 5 Mo.",
    "unsupported_type": "Format non accepté : seuls les fichiers PDF et DOCX sont acceptés.",
    "empty": "Aucun texte extractible : ce fichier est probablement scanné. Collez le texte à la main.",
    "corrupted": "Fichier corrompu, illisible ou protégé par mot de passe.",
}


class OffreCreation(BaseModel):
    texte_annonce: str


class TexteExtrait(BaseModel):
    """Texte brut d'une annonce importée : il n'est pas enregistré tant que l'offre n'est pas créée."""

    texte: str
    tronque: bool


class CritereEntree(BaseModel):
    libelle: str
    niveau: NiveauCritere
    description: str = ""
    code: CodeCritere | None = None

    @field_validator("libelle")
    @classmethod
    def _libelle_non_vide(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Le libellé d'un critère ne peut pas être vide.")
        return v


class CriteresValidation(BaseModel):
    criteres: list[CritereEntree] = Field(min_length=1)


class CritereSortie(BaseModel):
    id: UUID
    libelle: str
    niveau: NiveauCritere
    description: str
    code: CodeCritere | None


class OffreMiseAJour(BaseModel):
    """Renommage : seuls les champs fournis sont modifiés ; référence vide = effacée."""

    titre: str | None = Field(default=None, max_length=200)
    reference: str | None = Field(default=None, max_length=60)

    @field_validator("titre")
    @classmethod
    def _titre_non_vide(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = " ".join(v.split())
        if not v:
            raise ValueError("Le titre ne peut pas être vide.")
        return v

    @field_validator("reference")
    @classmethod
    def _reference_nettoyee(cls, v: str | None) -> str | None:
        return (v.strip() or None) if v is not None else None


class OffreSortie(BaseModel):
    id: UUID
    titre: str | None
    reference: str | None = None
    texte_annonce: str
    cree_le: datetime
    criteres_valides: bool
    criteres_valides_le: datetime | None
    criteres: list[CritereSortie]


class OffreResume(BaseModel):
    id: UUID
    titre: str | None
    reference: str | None = None
    cree_le: datetime
    criteres_valides: bool
    nb_criteres: int


def _criteres_de(session: Session, offre_id: UUID) -> list[Critere]:
    return list(session.exec(select(Critere).where(Critere.offre_id == offre_id)).all())


def _titre_affiche(offre: Offre) -> str | None:
    """Titre enregistré, sinon titre dérivé de l'annonce (jamais « Offre sans titre » si dérivable)."""
    return (offre.titre or "").strip() or deriver_titre(offre.texte_annonce)


def _sortie(session: Session, offre: Offre) -> OffreSortie:
    return OffreSortie(
        id=offre.id,
        titre=_titre_affiche(offre),
        reference=offre.reference,
        texte_annonce=offre.texte_annonce,
        cree_le=offre.cree_le,
        criteres_valides=offre.criteres_valides,
        criteres_valides_le=offre.criteres_valides_le,
        criteres=[
            CritereSortie(
                id=c.id, libelle=c.libelle, niveau=c.niveau, description=c.description, code=c.code
            )
            for c in _criteres_de(session, offre.id)
        ],
    )


def _offre_ou_404(session: Session, offre_id: UUID) -> Offre:
    offre = session.get(Offre, offre_id)
    if offre is None:
        raise HTTPException(status_code=404, detail="Offre introuvable.")
    return offre


@router.post("/extraction-texte", response_model=TexteExtrait)
async def extraire_texte_offre(fichier: UploadFile = File(...)) -> TexteExtrait:
    """Convertit une annonce PDF ou DOCX en texte. Rien n'est enregistré : l'utilisateur relit
    le texte puis lance l'analyse via POST /api/offres."""
    contenu = await fichier.read(MAX_FILE_BYTES + 1)  # lecture bornée
    resultat = parse(contenu)
    if resultat.status != "ok" or resultat.text is None:
        cle = resultat.reason if resultat.reason == "too_large" else resultat.status
        raise HTTPException(status_code=422, detail=MSG_IMPORT.get(cle, MSG_IMPORT["corrupted"]))
    return TexteExtrait(texte=resultat.text, tronque=resultat.truncated)


@router.post("", response_model=OffreSortie, status_code=201)
async def creer_offre(
    corps: OffreCreation,
    session: Session = Depends(get_session),
    client: LLMClient = Depends(get_llm_client),
) -> OffreSortie:
    """Crée une offre à partir de son texte d'annonce. Le LLM propose des critères, à valider ensuite."""
    try:
        extrait = await ExtracteurOffre(client).extract(corps.texte_annonce)
    except OffreInexploitableError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except ExtractionOffreEchecError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
    offre = Offre(texte_annonce=corps.texte_annonce, titre=extrait.titre, reference=extrait.reference)
    session.add(offre)
    session.flush()
    for c in extrait.criteres:
        session.add(
            Critere(
                offre_id=offre.id,
                libelle=c.libelle,
                niveau=c.niveau,
                description=c.description,
                code=c.code,
            )
        )
    session.commit()
    session.refresh(offre)
    return _sortie(session, offre)


@router.get("", response_model=list[OffreResume])
def lister_offres(session: Session = Depends(get_session)) -> list[OffreResume]:
    """Liste les offres enregistrées."""
    offres = session.exec(select(Offre).order_by(Offre.cree_le.desc())).all()
    return [
        OffreResume(
            id=o.id,
            titre=_titre_affiche(o),
            reference=o.reference,
            cree_le=o.cree_le,
            criteres_valides=o.criteres_valides,
            nb_criteres=len(_criteres_de(session, o.id)),
        )
        for o in offres
    ]


@router.put("/{offre_id}", response_model=OffreSortie)
def renommer_offre(
    offre_id: UUID, corps: OffreMiseAJour, session: Session = Depends(get_session)
) -> OffreSortie:
    """Modifie les informations d'une offre."""
    offre = _offre_ou_404(session, offre_id)
    champs = corps.model_fields_set
    if "titre" in champs and corps.titre is not None:
        offre.titre = corps.titre
    if "reference" in champs:
        offre.reference = corps.reference
    session.add(offre)
    session.commit()
    session.refresh(offre)
    return _sortie(session, offre)


@router.put("/{offre_id}/criteres", response_model=OffreSortie)
def valider_criteres(
    offre_id: UUID,
    corps: CriteresValidation,
    session: Session = Depends(get_session),
) -> OffreSortie:
    """Enregistre les critères validés par le recruteur pour une offre."""
    offre = _offre_ou_404(session, offre_id)
    # Les critères de même libellé conservent leur id : les statuts déjà calculés des candidats
    # (statuts_criteres, recalcul de clôture du pré-entretien) y font référence.
    anciens = list(_criteres_de(session, offre_id))
    existants: dict[str, Critere] = {}
    for ancien in anciens:
        existants.setdefault(ancien.libelle.strip().casefold(), ancien)
    conserves: set[UUID] = set()
    for c in corps.criteres:
        cle = c.libelle.strip().casefold()
        cr = existants.get(cle)
        if cr is not None and cr.id not in conserves:
            cr.niveau, cr.description, cr.code = c.niveau, c.description, c.code
            cr.libelle = c.libelle
            conserves.add(cr.id)
            session.add(cr)
        else:
            session.add(
                Critere(
                    offre_id=offre_id,
                    libelle=c.libelle,
                    niveau=c.niveau,
                    description=c.description,
                    code=c.code,
                )
            )
    for ancien in anciens:
        if ancien.id not in conserves:
            session.delete(ancien)
    offre.criteres_valides = True
    offre.criteres_valides_le = datetime.now(timezone.utc)
    session.add(offre)
    session.commit()
    session.refresh(offre)
    return _sortie(session, offre)


@router.get("/{offre_id}", response_model=OffreSortie)
def lire_offre(offre_id: UUID, session: Session = Depends(get_session)) -> OffreSortie:
    """Renvoie une offre avec ses critères."""
    return _sortie(session, _offre_ou_404(session, offre_id))
