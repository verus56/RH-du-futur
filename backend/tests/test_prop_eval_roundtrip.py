"""Property 26 : score borné et aller-retour de l'évaluation.

Feature: rh-du-futur-recrutement, Property 26: Score borné et aller-retour de l'évaluation

**Validates: Requirements 24.2, 18.25**
"""

from __future__ import annotations

import json
import math
from uuid import uuid4

from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from app.models.schemas import (
    AnalyseReponse,
    CompetenceManquante,
    EvaluationContenu,
    PointFort,
    Recommandation,
    ReferenceElement,
)
from app.models.tables import Evaluation
from app.services.evaluation_finale import valider_evaluation

PROP = "Feature: rh-du-futur-recrutement, Property 26: Score borné et aller-retour de l'évaluation"
PBT = settings(
    max_examples=100,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)

txt = st.text(
    alphabet=st.characters(blacklist_categories=("Cs",), blacklist_characters="\x00"),
    max_size=40,
)
opt_txt = st.one_of(st.none(), txt)

points_forts = st.builds(PointFort, texte=txt, source=st.sampled_from(["cv", "entretien"]), citation=txt)
competences = st.builds(
    CompetenceManquante, critere_id=st.uuids(), critere_libelle=txt, explication=txt
)
analyses = st.builds(
    AnalyseReponse,
    question_id=txt,
    question=txt,
    resume=txt,
    adequation=st.sampled_from(["adequate", "partielle", "insuffisante", "non_precisee"]),
    vigilance=opt_txt,
    citation=opt_txt,
)
references = st.builds(
    ReferenceElement,
    type=st.sampled_from(["point_fort", "competence_manquante", "analyse_reponse"]),
    index=st.integers(0, 10),
)
recommandations = st.builds(
    Recommandation,
    valeur=st.sampled_from(["accepter", "refuser", "approfondir"]),
    argumentaire=txt,
    references=st.lists(references, max_size=4),
)
contenus = st.builds(
    EvaluationContenu,
    score_global=st.integers(0, 100),
    niveau_confiance=st.sampled_from(["faible", "moyen", "eleve"]),
    points_forts=st.lists(points_forts, max_size=3),
    competences_manquantes=st.lists(competences, max_size=3),
    analyse_reponses=st.lists(analyses, max_size=3),
    recommandation=recommandations,
    limites=st.lists(txt, max_size=3),
)

# Valeurs brutes pouvant sortir du LLM
scores_bruts = st.one_of(
    st.integers(-(10**12), 10**12),
    st.integers(-(10**30), 10**30),
    st.floats(allow_nan=True, allow_infinity=True),
    st.floats(-1000, 1000),
    st.sampled_from([49.5, 50.5, 0.5, 99.5, 100.5, -0.5, -49.5, True, False]),
    st.integers(-500, 500).map(str),
    st.floats(-500, 500, allow_nan=False).map(repr),
    st.sampled_from(["49.5", " 72 ", "abc", "", "nan", "inf", "-inf"]),
)


def _attendu(brut) -> int:
    try:
        n = int(round(float(brut)))
    except (TypeError, ValueError, OverflowError):
        n = 0
    return max(0, min(100, n))


@PBT
@given(c=contenus)
def test_json_roundtrip(c: EvaluationContenu) -> None:
    print(PROP)
    assert EvaluationContenu.model_validate_json(c.model_dump_json()) == c
    assert EvaluationContenu.model_validate(json.loads(c.model_dump_json())) == c


@PBT
@given(c=contenus)
def test_roundtrip_colonne_json_evaluation(c: EvaluationContenu) -> None:
    print(PROP)
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    try:
        SQLModel.metadata.create_all(engine, tables=[Evaluation.__table__])
        cid = uuid4()
        with Session(engine) as s:
            s.add(Evaluation(candidat_id=cid, statut="termine", contenu=c, version_precedente=c))
            s.commit()
        with Session(engine) as s:
            ev = s.exec(select(Evaluation).where(Evaluation.candidat_id == cid)).one()
            assert ev.contenu == c
            assert ev.version_precedente == c
    finally:
        engine.dispose()


@PBT
@given(base=contenus, brut=scores_bruts)
def test_score_toujours_entier_borne(base: EvaluationContenu, brut) -> None:
    print(PROP)
    c = EvaluationContenu.model_construct(**{**base.__dict__, "score_global": brut})
    res, _ = valider_evaluation(c, "", [], [], {})
    assert type(res.score_global) is int
    assert 0 <= res.score_global <= 100
    assert res.score_global == _attendu(brut)
    # le résultat reste un contenu valide qui fait l'aller-retour JSON
    assert EvaluationContenu.model_validate_json(res.model_dump_json()) == res


def test_arrondi_deterministe_et_cas_limites() -> None:
    base = EvaluationContenu(
        score_global=0,
        niveau_confiance="faible",
        recommandation=Recommandation(valeur="approfondir", argumentaire="x"),
    )
    attendus = {49.5: 50, 50.5: 50, -3: 0, 250: 100, 10**40: 100,
                True: 1, False: 0, "72": 72, -1e9: 0, 100.4: 100}
    for brut, att in attendus.items():
        c = EvaluationContenu.model_construct(**{**base.__dict__, "score_global": brut})
        r1, _ = valider_evaluation(c, "", [], [], {})
        r2, _ = valider_evaluation(c, "", [], [], {})
        assert r1.score_global == r2.score_global == att
    assert math.isfinite(r1.score_global)


def test_schema_strict_sans_ref_defs_default_et_tout_requis() -> None:
    schema = EvaluationContenu.model_json_schema()
    texte = json.dumps(schema)
    assert "$ref" not in texte and "$defs" not in texte
    assert '"default"' not in texte

    def verifie(n) -> None:
        if isinstance(n, dict):
            if n.get("type") == "object" and "properties" in n:
                assert set(n["required"]) == set(n["properties"])
                assert n["additionalProperties"] is False
            for k, v in n.items():
                if k != "properties":
                    verifie(v)
                else:
                    for sous in v.values():
                        verifie(sous)
        elif isinstance(n, list):
            for x in n:
                verifie(x)

    verifie(schema)
    assert set(schema["required"]) == set(EvaluationContenu.model_fields) - {"avertissements", "nb_elements_ecartes"}
