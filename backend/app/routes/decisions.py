"""Routes de messagerie du recruteur (tâches 13.1, 20.4 ; exigences 9.2-9.9, 9.14, 25.8).

- ``PUT  /api/candidats/{id}/messages/{mid}`` : modifie le brouillon avant envoi.
- ``POST /api/candidats/{id}/messages/{mid}/envoyer`` : confirmation individuelle -> « envoyé (simulé) ».
  C'est le seul chemin d'envoi d'un Message_Candidat (aucun envoi automatique).
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session

from app.db import get_session
from app.models.tables import Candidat, MessageCandidat
from app.routes.candidats import MessageSortie
from app.routes.kanban_actions import verifier_transition
from app.services import service_messaging as sm

router = APIRouter(tags=["decisions"])


class MessageEdition(BaseModel):
    contenu: str = Field(min_length=1, max_length=sm.MAX_CHARS)


def _msg_sortie(m: MessageCandidat) -> MessageSortie:
    return MessageSortie(id=m.id, contenu=m.contenu, statut=m.statut, date_envoi=m.date_envoi,
                         type_decision=m.type_decision)


def _candidat_ou_404(session: Session, candidat_id: UUID) -> Candidat:
    c = session.get(Candidat, candidat_id)
    if c is None:
        raise HTTPException(status_code=404, detail="Candidat introuvable.")
    return c


def _message_ou_404(session: Session, candidat_id: UUID, message_id: UUID) -> MessageCandidat:
    m = session.get(MessageCandidat, message_id)
    if m is None or m.candidat_id != candidat_id:
        raise HTTPException(status_code=404, detail="Message introuvable.")
    return m


@router.put("/api/candidats/{candidat_id}/messages/{message_id}", response_model=MessageSortie)
def modifier_message(
    candidat_id: UUID,
    message_id: UUID,
    corps: MessageEdition,
    session: Session = Depends(get_session),
) -> MessageSortie:
    """Modifie le brouillon de message d'un candidat avant envoi."""
    _candidat_ou_404(session, candidat_id)
    m = _message_ou_404(session, candidat_id, message_id)
    try:
        m = sm.modifier_message(session, m, corps.contenu)
    except sm.MessageDejaEnvoye:
        raise HTTPException(status_code=409, detail="Ce message a déjà été envoyé.") from None
    return _msg_sortie(m)


@router.post(
    "/api/candidats/{candidat_id}/messages/{message_id}/envoyer", response_model=MessageSortie
)
def envoyer_message(
    candidat_id: UUID, message_id: UUID, session: Session = Depends(get_session)
) -> MessageSortie:
    """Confirme l'envoi d'un message au candidat. L'envoi est simulé et la décision est enregistrée."""
    _candidat_ou_404(session, candidat_id)
    c = _candidat_ou_404(session, candidat_id)
    m = _message_ou_404(session, candidat_id, message_id)
    if m.type_decision == "inviter" and m.statut != sm.STATUT_ENVOYE:
        # Mail d'invitation : envoi simulé après relecture, sans enregistrer de décision.
        if not sm.decision_envoyable(session, c, m.contenu):
            raise HTTPException(
                status_code=422,
                detail="Le message ne peut pas être envoyé : il ne doit contenir ni score, "
                "ni recommandation, ni verdict, ni nom d'un autre candidat, ni champ à remplir "
                "(ex. [Prénom]). Modifiez le texte puis confirmez à nouveau.",
            )
        return _msg_sortie(sm.envoyer_message(session, m))
    if m.type_decision is None or m.statut == sm.STATUT_ENVOYE:
        return _msg_sortie(sm.envoyer_message(session, m))  # message ordinaire ou déjà confirmé
    if not sm.decision_envoyable(session, c, m.contenu):
        raise HTTPException(
            status_code=422,
            detail="Le message ne peut pas être envoyé : il ne doit contenir ni score, "
            "ni recommandation, ni verdict, ni nom d'un autre candidat, ni champ à remplir "
            "(ex. [Prénom]). Modifiez le texte puis confirmez à nouveau.",
        )
    # Brouillon de Décision_Finale : la confirmation enregistre la décision (transition vérifiée)
    maintenant = datetime.now(timezone.utc)
    verifier_transition(session, c, m.type_decision, maintenant)
    m = sm.envoyer_message(session, m)
    sm.enregistrer_decision(session, c, m, maintenant)
    return _msg_sortie(m)
