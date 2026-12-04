"""Property 27 : cohérence structurelle de l'évaluation validée.

Feature: rh-du-futur-recrutement, Property 27: Cohérence structurelle de l'évaluation validée

**Validates: Requirements 24.4, 24.5, 24.6**
"""

from __future__ import annotations

from uuid import UUID, uuid4

from hypothesis import HealthCheck, given, settings, strategies as st

from app.models.schemas import (
    AnalyseReponse,
    CompetenceManquante,
    EvaluationContenu,
    PointFort,
    Recommandation,
    ReferenceElement,
)
from app.services.evaluation_finale import (
    RESUME_NON_ANALYSE,
    CritereEvaluation,
    EchangeTranscrit,
    valider_evaluation,
)

MOTS = ["projet", "equipe", "python", "livraison", "qualite", "outil", "mission", "rapport"]
texte = st.lists(st.sampled_from(MOTS), min_size=1, max_size=5).map(" ".join)

QIDS = [f"q{i}" for i in range(6)] + ["inconnue", "autre"]


@st.composite
def scenarios(draw):
    asked = draw(st.lists(st.sampled_from(QIDS[:6]), min_size=0, max_size=5, unique=True))
    crit_ids = [uuid4() for _ in range(draw(st.integers(0, 4)))]
    criteres = [
        CritereEvaluation(id=cid, libelle=f"critere {i} {draw(st.sampled_from(MOTS))}", niveau="requis")
        for i, cid in enumerate(crit_ids)
    ]
    questions = {q: draw(texte) for q in asked}
    echanges = [EchangeTranscrit(q, questions[q], draw(texte)) for q in asked]

    analyses = [
        AnalyseReponse(
            question_id=draw(st.sampled_from(QIDS)),  # doublons, inconnues, manquantes
            question=draw(texte),
            resume=draw(texte),
            adequation=draw(st.sampled_from(["adequate", "partielle", "insuffisante", "non_precisee"])),
        )
        for _ in range(draw(st.integers(0, 8)))
    ]
    competences = [
        CompetenceManquante(
            critere_id=draw(st.sampled_from(crit_ids + [uuid4()])) if crit_ids else uuid4(),
            critere_libelle=draw(texte),
            explication=draw(texte),
        )
        for _ in range(draw(st.integers(0, 4)))
    ]
    points_forts = [
        PointFort(texte=draw(texte), source="cv", citation=draw(texte))
        for _ in range(draw(st.integers(0, 3)))
    ]
    refs = [
        ReferenceElement(
            type=draw(st.sampled_from(["point_fort", "competence_manquante", "analyse_reponse"])),
            index=draw(st.integers(0, 10)),  # indices éventuellement inexistants
        )
        for _ in range(draw(st.integers(0, 5)))
    ]
    contenu = EvaluationContenu(
        score_global=draw(st.integers(0, 100)),
        niveau_confiance=draw(st.sampled_from(["faible", "moyen", "eleve"])),
        points_forts=points_forts,
        competences_manquantes=competences,
        analyse_reponses=analyses,
        recommandation=Recommandation(
            valeur=draw(st.sampled_from(["accepter", "refuser", "approfondir"])),
            argumentaire=draw(texte),
            references=refs,
        ),
        limites=[],
    )
    as_mapping = draw(st.booleans())
    return contenu, echanges, criteres, (questions if as_mapping else list(asked)), asked, crit_ids


def _sans_limites(c: EvaluationContenu) -> dict:
    d = c.model_dump(mode="json")
    d.pop("limites")
    d.pop("avertissements")
    d.pop("nb_elements_ecartes")
    return d


@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(scenarios())
def test_property_27_coherence_structurelle(scenario):
    # Feature: rh-du-futur-recrutement, Property 27: Cohérence structurelle de l'évaluation validée
    contenu, echanges, criteres, posees, asked, crit_ids = scenario
    cv = "profil de test"

    valide, _ = valider_evaluation(contenu, cv, echanges, criteres, posees)

    # 24.4 : une analyse par question posée, dans l'ordre, sans doublon ni identifiant inconnu
    assert [a.question_id for a in valide.analyse_reponses] == asked

    # 24.5 : chaque compétence manquante référence un critère de l'offre
    ids = {str(i) for i in crit_ids}
    assert all(str(c.critere_id) in ids for c in valide.competences_manquantes)

    # 24.6 : recommandation appuyée sur un élément existant non neutre, sinon approfondir/faible
    reco = valide.recommandation
    existants = 0
    for r in reco.references:
        if r.type == "point_fort":
            assert r.index < len(valide.points_forts)
            existants += 1
        elif r.type == "analyse_reponse":
            assert r.index < len(valide.analyse_reponses)
            if valide.analyse_reponses[r.index].resume != RESUME_NON_ANALYSE:
                existants += 1
        else:
            assert r.index < len(valide.competences_manquantes)
    if existants == 0:
        assert reco.valeur == "approfondir"
        assert valide.niveau_confiance == "faible"

    # Idempotence (hors duplication des avertissements dans « limites »)
    deux, _ = valider_evaluation(valide, cv, echanges, criteres, posees)
    assert _sans_limites(deux) == _sans_limites(valide)

    # Re-validation par le schéma
    EvaluationContenu.model_validate(valide.model_dump(mode="python"))
    assert isinstance(valide.competences_manquantes, list)
    for c in valide.competences_manquantes:
        assert isinstance(c.critere_id, UUID)
