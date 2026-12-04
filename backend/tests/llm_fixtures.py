"""Fixtures de réponses LLM enregistrées pour les 6 CV d'exemple (tâche 15.1, exigence 18.17).

Les JSON de ``tests/fixtures/llm/`` sont rejoués par ``FixtureLLMClient`` : un client LLM
substituable, déterministe, qui choisit sa réponse d'après le CONTENU du prompt (schéma demandé
+ marqueur propre au CV), donc indépendant de l'ordre d'arrivée (lot traité en parallèle).

Fichiers :
- ``offre_extraction.json``  : ``OffreExtraite`` (critères ORV-LOG-2611 avec codes/niveaux).
- ``profil_<cv>.json``       : ``ProfilStructure`` (citations mot pour mot du texte anonymisé).
- ``statuts_<cv>.json``      : statuts LLM par ``code`` de critère (le management n'y figure pas :
  il est calculé par le moteur de règles). Le loader substitue le ``critere_id`` réel (UUID) lu
  dans le prompt d'évaluation.

Note français : aucun des 6 CV ne déclare le niveau de français hors Ana (B1). Pour les 5 autres,
le statut « rempli » repose sur une citation légitime : le diplôme obtenu en France, dans un CV
rédigé en français (le champ ``explication`` le précise).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from app.services.evaluateur_criteres import EvaluationLLM, StatutLLM
from app.services.extracteur_cv import ProfilStructure
from app.services.extracteur_offre import OffreExtraite
from app.services.verificateur_citations import normalise

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "llm"
SEED_CVS_DIR = Path(__file__).resolve().parent.parent / "seed_data" / "cvs"

# clé de fixture -> (fichier CV de seed, marqueur unique présent dans le texte anonymisé)
CVS: dict[str, tuple[str, str]] = {
    "karim": ("cv01_karim_benali.docx", "bricoval"),
    "lea": ("cv02_lea_fontaine.docx", "modalia"),
    "thomas": ("cv03_thomas_rey.docx", "altaïr conseil"),
    "ines": ("cv04_ines_morel.docx", "cheffe de rayon textile"),
    "paul": ("cv05_paul_vasseur.docx", "transalp"),
    "ana": ("cv06_ana_ribeiro.docx", "supermercados norte"),
}

# Verdicts attendus une fois le pipeline complet rejoué sur ces fixtures.
VERDICTS_ATTENDUS = {
    "karim": "a_rencontrer",
    "lea": "a_examiner",
    "thomas": "non_retenu",
    "ines": "non_retenu",
    "paul": "a_examiner",
    "ana": "a_examiner",
}


def _lire(nom: str) -> dict[str, Any]:
    return json.loads((FIXTURES_DIR / nom).read_text(encoding="utf-8"))


def offre_extraction() -> dict[str, Any]:
    return _lire("offre_extraction.json")


def profil(cv: str) -> dict[str, Any]:
    return _lire(f"profil_{cv}.json")


def statuts(cv: str) -> list[dict[str, Any]]:
    return _lire(f"statuts_{cv}.json")["evaluations"]


def texte_anonymise(cv: str) -> str:
    """Texte anonymisé tel que le voit le LLM dans le pipeline (parsing puis anonymisation)."""
    from app.services import anonymiseur, parseur_cv

    data = (SEED_CVS_DIR / CVS[cv][0]).read_bytes()
    res = parseur_cv.parse(data, "")
    assert res.status == "ok" and res.text
    return anonymiseur.anonymize(res.text)


def toutes_les_citations(cv: str) -> list[str]:
    """Toutes les citations des fixtures d'un CV (profil + statuts)."""
    p = ProfilStructure.model_validate(profil(cv))
    cits = [e.citation for e in p.experiences]
    for liste in (p.outils, p.langues, p.certifications):
        cits += [i.citation for i in liste]
    if p.formation:
        cits.append(p.formation.citation)
    if p.interruption_carriere:
        cits.append(p.interruption_carriere.citation)
    cits += [s["citation"] for s in statuts(cv) if s.get("citation")]
    return cits


def valider_schemas(cv: str) -> None:
    ProfilStructure.model_validate(profil(cv))
    for s in statuts(cv):
        StatutLLM.model_validate({**s, "critere_id": s["code"]})


def _cv_du_prompt(prompt: str) -> str:
    p = normalise(prompt)
    trouves = [k for k, (_, marqueur) in CVS.items() if marqueur in p]
    if len(trouves) != 1:
        raise LookupError(f"CV non identifiable dans le prompt (candidats : {trouves})")
    return trouves[0]


_RE_CRITERES = re.compile(r"CRITÈRES \(JSON\) :\n(.*?)\n\nLANGUES DÉCLARÉES", re.S)


class FixtureLLMClient:
    """Client LLM rejouant les fixtures selon le contenu du prompt (sûr en parallèle)."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []  # (nom du schéma, CV ou "")

    async def complete_structured(self, prompt, json_schema, model=None, timeout=20.0):
        nom = getattr(json_schema, "__name__", "dict")
        if json_schema is OffreExtraite:
            self.calls.append((nom, ""))
            return offre_extraction()
        cv = _cv_du_prompt(prompt)
        self.calls.append((nom, cv))
        if json_schema is ProfilStructure:
            return profil(cv)
        if json_schema is EvaluationLLM:
            m = _RE_CRITERES.search(prompt)
            if not m:
                raise LookupError("liste de critères introuvable dans le prompt")
            par_code = {s["code"]: s for s in statuts(cv)}
            evals = []
            for c in json.loads(m.group(1)):
                s = par_code.get(c.get("code"))
                if s is None:  # critère sans fixture : aucune information
                    s = {"statut": "inconnu", "citation": None, "explication": "Non couvert."}
                evals.append(
                    {
                        "critere_id": c["critere_id"],
                        "statut": s["statut"],
                        "citation": s.get("citation"),
                        "explication": s.get("explication"),
                    }
                )
            return {"evaluations": evals}
        raise LookupError(f"schéma non géré : {nom}")


def _unused(_: type[BaseModel]) -> None:  # pragma: no cover
    return None
