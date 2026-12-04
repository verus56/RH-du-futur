"""Tout modèle passé à ``complete_structured`` doit donner un schéma compatible « strict »."""

from __future__ import annotations

import json

import pytest

from app.models.schemas import ProfilStructure
from app.services.evaluateur_criteres import EvaluationLLM
from app.services.extracteur_offre import OffreExtraite
from app.services.service_entretien import AnalyseMessage, QuestionsExperience, QuestionsPersonnalisees
from app.services.service_messaging import MessageGenere

MODELES = [
    ProfilStructure,
    EvaluationLLM,
    OffreExtraite,
    AnalyseMessage,
    QuestionsPersonnalisees,
    QuestionsExperience,
    MessageGenere,
]


def _verifier(n: object) -> None:
    if isinstance(n, dict):
        if "properties" in n:
            assert n.get("additionalProperties") is False
            assert set(n["required"]) == set(n["properties"])
        assert "default" not in n
        for v in n.values():
            _verifier(v)
    elif isinstance(n, list):
        for v in n:
            _verifier(v)


@pytest.mark.parametrize("modele", MODELES, ids=lambda m: m.__name__)
def test_schema_strict_compatible(modele) -> None:
    schema = modele.model_json_schema()
    brut = json.dumps(schema)
    assert "$ref" not in brut and "$defs" not in brut
    assert schema.get("additionalProperties") is False
    _verifier(schema)
