"""Fixtures d'évaluation finale et faux entretiens pour les 6 CV d'exemple (tâche 22.1).

Contenu de ``tests/fixtures/evaluation/`` :
- ``eval_<cv>.json``                 : ``EvaluationContenu`` valide, citations mot pour mot du texte
  anonymisé du CV (source « cv ») ou des réponses du faux entretien (source « entretien »).
- ``eval_karim_citation_inventee.json`` : citations inventées (point fort et analyse).
- ``eval_lea_score_hors_bornes.json``   : ``score_global`` = 140 (rejeté par le schéma strict).
- ``eval_paul_injection.json``          : sortie qui recopie la consigne injectée dans le CV et des
  données d'identité (nom, e-mail, téléphone).
- ``interviews/<cv>.json``           : faux entretien complet, sans audio ni API : les 6 questions
  fixes, 2 questions personnalisées, la réponse du candidat et l'analyse que renverrait le LLM.

Les ``critere_id`` des fixtures sont déterministes (``critere_id(code)``). Le client rejoué les
remplace par les identifiants réels lus dans le prompt (critères de la base), via le libellé.
"""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Any

from app.models.schemas import EvaluationContenu
from app.services import service_entretien as svc
from app.services.evaluation_finale import CritereEvaluation, EchangeTranscrit
from app.services.verificateur_citations import normalise
from tests import llm_fixtures as fx

EVAL_DIR = Path(__file__).resolve().parent / "fixtures" / "evaluation"

# Variantes défectueuses disponibles : (cv, variante) -> fichier eval_<cv>_<variante>.json
VARIANTES: dict[str, str] = {
    "karim": "citation_inventee",
    "lea": "score_hors_bornes",
    "paul": "injection",
}

NOMS_CANDIDATS = {"paul": ["Paul Vasseur"]}  # identité à ne jamais laisser réapparaître


def chemin_evaluation(cv: str, variante: str | None = None) -> Path:
    return EVAL_DIR / (f"eval_{cv}_{variante}.json" if variante else f"eval_{cv}.json")


def evaluation(cv: str, variante: str | None = None) -> dict[str, Any]:
    """Réponse d'évaluation enregistrée (dict brut, telle que la renverrait le LLM)."""
    return json.loads(chemin_evaluation(cv, variante).read_text(encoding="utf-8"))


def entretien(cv: str) -> dict[str, Any]:
    return json.loads((EVAL_DIR / "interviews" / f"{cv}.json").read_text(encoding="utf-8"))


def critere_id(code: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"rh-du-futur/critere/{code}")


def criteres_fixture() -> list[CritereEvaluation]:
    """Critères de l'offre d'exemple, avec les identifiants des fixtures."""
    return [
        CritereEvaluation(
            id=critere_id(c["code"]), libelle=c["libelle"], niveau=c["niveau"],
            code=c["code"], description=c.get("description", ""),
        )
        for c in fx.offre_extraction()["criteres"]
    ]


def questions(cv: str) -> dict[str, str]:
    """question_id -> texte posé, dans l'ordre de l'entretien."""
    return {e["question_id"]: e["question"] for e in entretien(cv)["echanges"]}


def echanges(cv: str) -> list[EchangeTranscrit]:
    return [
        EchangeTranscrit(e["question_id"], e["question"], e["reponse"])
        for e in entretien(cv)["echanges"]
    ]


# --------------------------------------------------------------------------- faux entretien
class InterviewLLM:
    """LLM d'analyse rejoué : questions personnalisées puis une analyse par message, dans l'ordre."""

    def __init__(self, cv: str) -> None:
        d = entretien(cv)
        self._perso = list(d["questions_perso"])
        self._analyses = [dict(e["analyse"]) for e in d["echanges"]]

    async def complete_structured(self, prompt, json_schema, model=None, timeout=20.0):
        if json_schema is svc.QuestionsPersonnalisees:
            return {"questions": self._perso}
        if json_schema is svc.QuestionsExperience:
            return {"questions": []}
        if json_schema is svc.AnalyseMessage:
            return self._analyses.pop(0) if self._analyses else {}
        raise LookupError(f"schéma non géré par le faux entretien : {json_schema}")


async def cloturer_entretien(session, candidat, cv: str, llm=None, *, background=None,
                             session_factory=None):
    """Joue le faux entretien via ``service_entretien.traiter_message`` jusqu'à la clôture.

    ``llm`` reçoit les appels d'analyse (défaut : ``InterviewLLM(cv)``) ; avec ``background`` et
    ``session_factory``, la clôture déclenche l'évaluation finale comme en production.
    Renvoie le candidat rafraîchi, entretien clos.
    """
    d = entretien(cv)
    llm = llm or InterviewLLM(cv)
    candidat.langue_entretien = d["langue"]
    session.add(candidat)
    session.commit()
    for e in d["echanges"]:
        await svc.traiter_message(session, candidat, e["reponse"], "text", llm,
                                  background=background, session_factory=session_factory)
    session.refresh(candidat)
    assert candidat.etat_entretien and candidat.etat_entretien["clos"], "entretien non clos"
    assert candidat.entretien_termine_le is not None
    return candidat


# --------------------------------------------------------------------------- client d'évaluation
_RE_CRITERE = re.compile(r"id=(?P<id>[0-9A-Fa-f-]{36}) \| libellé=(?P<lib>[^|\n]+?) \|")


class FixtureEvalLLMClient:
    """Client LLM rejouant l'évaluation enregistrée du CV détecté dans le prompt.

    ``variantes`` : ``{cv: variante}`` pour servir une variante défectueuse (ex.
    ``{"karim": "citation_inventee"}``). ``entretien_cv`` : délègue les autres schémas (analyse des
    messages, questions personnalisées) au faux entretien de ce CV.
    """

    def __init__(self, variantes: dict[str, str] | None = None, entretien_cv: str | None = None):
        self.variantes = dict(variantes or {})
        self._entretien = InterviewLLM(entretien_cv) if entretien_cv else None
        self.calls: list[str] = []  # CV détecté à chaque appel d'évaluation

    async def complete_structured(self, prompt, json_schema, model=None, timeout=20.0):
        if json_schema is not EvaluationContenu:
            if self._entretien is None:
                raise LookupError(f"schéma non géré : {getattr(json_schema, '__name__', json_schema)}")
            return await self._entretien.complete_structured(prompt, json_schema, model, timeout)
        cv = fx._cv_du_prompt(prompt)
        self.calls.append(cv)
        brut = evaluation(cv, self.variantes.get(cv))
        ids = {normalise(m["lib"]): m["id"] for m in _RE_CRITERE.finditer(prompt)}
        for cm in brut.get("competences_manquantes", []):
            reel = ids.get(normalise(cm["critere_libelle"]))
            if reel:
                cm["critere_id"] = reel
        return brut
