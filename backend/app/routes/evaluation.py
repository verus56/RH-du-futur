"""Relance de l'Évaluation_Finale (tâche 21.3 ; exigences 23, 16.12).

``POST /api/candidats/{id}/evaluation/relancer`` : 409 si le pré-entretien n'est pas clos ou si
une évaluation est déjà en cours ; sinon bascule atomique en ``en_cours`` (le contenu précédent
reste dans ``version_precedente`` jusqu'à validation du nouveau) et exécution en tâche de fond (202).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlmodel import Session

from app.db import get_session
from app.models.tables import Candidat
from app.services import evaluation_finale as ef
from app.services.llm_client import LLMClient, get_llm_client

router = APIRouter(tags=["evaluation"])


def _entretien_clos(c: Candidat) -> bool:
    etat = c.etat_entretien
    return c.entretien_termine_le is not None or (isinstance(etat, dict) and etat.get("clos") is True)


@router.post("/api/candidats/{candidat_id}/evaluation/relancer", status_code=202)
def relancer_evaluation(
    candidat_id: UUID,
    background: BackgroundTasks,
    session: Session = Depends(get_session),
    llm: LLMClient = Depends(get_llm_client),
) -> JSONResponse:
    """Relance l'évaluation finale d'un candidat. Répond 202 ; 409 si l'entretien n'est pas clos ou si une évaluation est déjà en cours."""
    c = session.get(Candidat, candidat_id)
    if c is None:
        raise HTTPException(status_code=404, detail="Candidat introuvable.")
    if not _entretien_clos(c):
        raise HTTPException(status_code=409, detail=ef.MSG_ENTRETIEN_NON_CLOS)
    engine = session.get_bind()
    if not ef.declencher(c.id, lambda: Session(engine), llm, background, relance=True):
        raise HTTPException(status_code=409, detail=ef.MSG_DEJA_EN_COURS)
    return JSONResponse(status_code=202, content={"statut": "en_cours"})
