"""Routes de transition du Tableau_Kanban (tâche 20.3 ; exigences 22 et 25).

Toutes les transitions passent par ``app.kanban.transition`` (table de l'exigence 22) ; une
transition non autorisée renvoie 409 avec le code ``transition_interdite`` (ou
``confirmation_requise``) et un message français. Chaque transition enregistre une
Action_Recruteur datée.

La Décision_Finale n'est PAS enregistrée à la création du brouillon : elle l'est à la
confirmation d'envoi du message (``POST /api/candidats/{id}/messages/{mid}/envoyer``, voir
``routes/decisions.py``).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, func, select

from app import kanban
from app.db import get_session
from app.models.tables import ActionRecruteur, Candidat, EchangeEntretien
from app.routes.candidats import MessageSortie
from app.services import service_entretien as svc
from app.services import service_messaging as sm
from app.services.llm_client import LLMClient, get_llm_client

router = APIRouter(tags=["kanban"])


class RetraitEntree(BaseModel):
    confirmer: bool = False


class DecisionEntree(BaseModel):
    type: Literal["accepter", "refuser"]


class TransitionSortie(BaseModel):
    colonne: str
    sous_groupe: str | None = None
    selection_entretien_le: datetime | None = None
    decision_finale: Literal["accepter", "refuser"] | None = None
    chemin_lien: str | None = None
    lien_expire_le: datetime | None = None
    message: MessageSortie | None = None


# --------------------------------------------------------------------------- helpers
def _candidat_ou_404(session: Session, candidat_id: UUID) -> Candidat:
    c = session.get(Candidat, candidat_id)
    if c is None:
        raise HTTPException(status_code=404, detail="Candidat introuvable.")
    return c


def etat_kanban(session: Session, c: Candidat, maintenant: datetime) -> kanban.EtatKanban:
    nb = session.exec(
        select(func.count()).select_from(EchangeEntretien).where(EchangeEntretien.candidat_id == c.id)
    ).one()
    termine = c.entretien_termine_le
    if termine is None and (c.etat_entretien or {}).get("clos"):
        termine = maintenant  # clôture constatée par l'état sérialisé (date non encore posée)
    return kanban.EtatKanban(
        verdict=c.verdict.verdict if c.verdict else None,
        etat_traitement=c.etat_traitement,
        selection_entretien_le=c.selection_entretien_le,
        entretien_termine_le=termine,
        decision_finale=c.decision_finale,
        entretien_demarre=nb > 0,
    )


def verifier_transition(
    session: Session, c: Candidat, action: str, maintenant: datetime, *, confirmer: bool = False
) -> kanban.EtatKanban:
    """Applique ``kanban.transition`` ; convertit l'erreur en 409 explicite."""
    try:
        return kanban.transition(
            etat_kanban(session, c, maintenant), action, maintenant=maintenant, confirmer=confirmer
        )
    except kanban.TransitionInterdite as exc:
        raise HTTPException(
            status_code=409, detail={"code": exc.code, "message": exc.message}
        ) from None


def _action(session: Session, c: Candidat, type_: str, maintenant: datetime) -> None:
    session.add(ActionRecruteur(candidat_id=c.id, type=type_, date=maintenant))


def _sortie(session: Session, c: Candidat, message=None) -> TransitionSortie:
    etat = etat_kanban(session, c, datetime.now(timezone.utc))
    return TransitionSortie(
        colonne=kanban.colonne_de(etat),
        sous_groupe=kanban.sous_groupe_de(etat),
        selection_entretien_le=c.selection_entretien_le,
        decision_finale=c.decision_finale,
        chemin_lien=f"/entretien/{c.token_entretien}" if c.token_entretien else None,
        lien_expire_le=c.token_expire_le if c.token_entretien else None,
        message=(
            MessageSortie(
                id=message.id, contenu=message.contenu, statut=message.statut,
                type_decision=message.type_decision,
                date_envoi=message.date_envoi,
            ) if message is not None else None
        ),
    )


# --------------------------------------------------------------------------- routes
@router.post("/api/candidats/{candidat_id}/selection-entretien", response_model=TransitionSortie)
async def selection_entretien(
    candidat_id: UUID,
    session: Session = Depends(get_session),
    llm: LLMClient = Depends(get_llm_client),
) -> TransitionSortie:
    """Sélectionne le candidat pour un entretien et crée son lien de pré-entretien."""
    c = _candidat_ou_404(session, candidat_id)
    now = datetime.now(timezone.utc)
    verifier_transition(session, c, "selectionner_entretien", now)
    c.selection_entretien_le = now
    session.add(c)
    _action(session, c, "selection_entretien", now)
    session.commit()
    session.refresh(c)
    c = svc.generer_invitation(session, c, now)  # Lien_Candidat ; Verdict inchangé
    # Brouillon du mail d'invitation (avec le lien), à relire puis envoyer (simulé) par le recruteur.
    message = await sm.generer_brouillon_invitation(session, c, llm)
    session.refresh(c)
    return _sortie(session, c, message)


@router.post("/api/candidats/{candidat_id}/retirer", response_model=TransitionSortie)
def retirer(
    candidat_id: UUID,
    corps: RetraitEntree | None = None,
    confirmer: bool = False,
    session: Session = Depends(get_session),
) -> TransitionSortie:
    """Retire le candidat de la sélection et révoque son lien. Demande une confirmation si l'entretien a commencé."""
    c = _candidat_ou_404(session, candidat_id)
    now = datetime.now(timezone.utc)
    confirme = confirmer or (corps is not None and corps.confirmer)
    verifier_transition(session, c, "retirer_selection", now, confirmer=confirme)
    c.selection_entretien_le = None
    c.token_entretien = None  # révocation : l'URL candidat renvoie le 404 générique
    c.token_expire_le = None
    session.add(c)
    _action(session, c, "retrait_selection", now)
    session.commit()
    session.refresh(c)
    return _sortie(session, c)


@router.post("/api/candidats/{candidat_id}/decision-finale", response_model=TransitionSortie, status_code=201)
async def decision_finale(
    candidat_id: UUID,
    corps: DecisionEntree,
    session: Session = Depends(get_session),
    llm: LLMClient = Depends(get_llm_client),
) -> TransitionSortie:
    """Crée le BROUILLON du message final ; la décision n'est enregistrée qu'à l'envoi confirmé."""
    c = _candidat_ou_404(session, candidat_id)
    verifier_transition(session, c, corps.type, datetime.now(timezone.utc))
    msg = await sm.generer_brouillon_decision(session, c, corps.type, llm)
    session.refresh(c)
    return _sortie(session, c, msg)


@router.post("/api/candidats/{candidat_id}/annulation", response_model=TransitionSortie)
def annulation(candidat_id: UUID, session: Session = Depends(get_session)) -> TransitionSortie:
    """Annule la décision finale du recruteur. La carte revient dans la colonne d'évaluation."""
    c = _candidat_ou_404(session, candidat_id)
    now = datetime.now(timezone.utc)
    verifier_transition(session, c, "annuler_decision", now)
    c.decision_finale = None
    c.decision_finale_le = None
    c.decision_finale_message_id = None  # le message envoyé reste dans l'historique
    session.add(c)
    _action(session, c, "annulation_decision", now)
    session.commit()
    session.refresh(c)
    return _sortie(session, c)
