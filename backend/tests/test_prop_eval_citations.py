"""Feature: rh-du-futur-recrutement, Property 25: Les citations retenues proviennent de leurs sources.

**Validates: Requirements 24.3, 24.7, 24.8, 18.26**
"""

from __future__ import annotations

import re
from uuid import uuid4

from hypothesis import HealthCheck, given, settings, strategies as st

from app.models.schemas import (
    AnalyseReponse,
    EvaluationContenu,
    PointFort,
    Recommandation,
    ReferenceElement,
)
from app.services.evaluation_finale import EchangeTranscrit, valider_evaluation

# Vocabulaires disjoints : une citation vraie d'une source n'apparaît jamais dans l'autre.
MOTS_CV = ["python", "docker", "kubernetes", "terraform", "ansible", "linux", "postgres", "redis"]
MOTS_ENT = ["equipe", "projet", "livraison", "agile", "mentorat", "migration", "audit", "support"]
MASQUE = "[MASQUÉ]"

mots_cv = st.sampled_from(MOTS_CV + [MASQUE])
mots_ent = st.sampled_from(MOTS_ENT)


def _texte(mots: st.SearchStrategy[str]) -> st.SearchStrategy[str]:
    return st.lists(mots, min_size=3, max_size=25).map(" ".join)


@st.composite
def _citation(draw, texte: str, vraie: bool, idx: int, tag: str) -> str:
    if not vraie:
        return f"zzfabrique {tag} {idx} {draw(st.integers(0, 999))}"
    mots = texte.split(" ")
    i = draw(st.integers(0, len(mots) - 1))
    j = draw(st.integers(i + 1, len(mots)))
    sous = " ".join(mots[i:j])
    # variation de casse / espaces : couverte par la normalisation
    return draw(st.sampled_from([sous, sous.upper().replace("[MASQUÉ]", MASQUE), sous.replace(" ", "  ")]))


@st.composite
def _scenario(draw):
    cv = draw(_texte(mots_cv))
    n_q = draw(st.integers(1, 4))
    echanges = [
        EchangeTranscrit(question_id=f"q{k}", question=f"Question {k} ?", reponse=draw(_texte(mots_ent)))
        for k in range(n_q)
    ]
    # points forts : (source, vraie, citation_croisee)
    pf_specs = draw(
        st.lists(
            st.tuples(st.sampled_from(["cv", "entretien"]), st.booleans(), st.booleans()),
            max_size=5,
        )
    )
    points_forts: list[PointFort] = []
    attendu_pf: list[bool] = []
    for k, (source, vraie, croisee) in enumerate(pf_specs):
        propre = cv if source == "cv" else draw(st.sampled_from(echanges)).reponse
        autre = draw(st.sampled_from(echanges)).reponse if source == "cv" else cv
        if vraie and croisee:
            cit = draw(_citation(autre, True, k, "pf"))  # vraie mais de la mauvaise source
            ok = False
        else:
            cit = draw(_citation(propre, vraie, k, "pf"))
            ok = vraie
        points_forts.append(PointFort(texte=f"Atout {k}", source=source, citation=cit))
        attendu_pf.append(ok)
    analyses: list[AnalyseReponse] = []
    attendu_an: list[bool] = []
    for k, e in enumerate(echanges):
        mode = draw(st.sampled_from(["vraie", "fabriquee", "cv", "autre_reponse", "aucune"]))
        if mode == "vraie":
            cit, ok = draw(_citation(e.reponse, True, k, "an")), True
        elif mode == "fabriquee":
            cit, ok = draw(_citation(e.reponse, False, k, "an")), False
        elif mode == "cv":  # citation du CV déclarée comme issue de l'entretien
            cit, ok = draw(_citation(cv, True, k, "an")), False
        elif mode == "autre_reponse" and len(echanges) > 1:
            autres = [x for x in echanges if x.question_id != e.question_id and
                      not set(x.reponse.split()) & set(e.reponse.split())]
            if autres:
                cit, ok = draw(_citation(autres[0].reponse, True, k, "an")), False
            else:
                cit, ok = None, True
        else:
            cit, ok = None, True
        analyses.append(
            AnalyseReponse(
                question_id=e.question_id, question=e.question, resume=f"Reponse {k} claire",
                adequation="adequate", citation=cit,
            )
        )
        attendu_an.append(ok)
    refs = [ReferenceElement(type="point_fort", index=k) for k in range(len(points_forts))]
    refs += [ReferenceElement(type="analyse_reponse", index=k) for k in range(len(analyses))]
    contenu = EvaluationContenu(
        score_global=draw(st.integers(0, 100)),
        niveau_confiance=draw(st.sampled_from(["faible", "moyen", "eleve"])),
        points_forts=points_forts,
        analyse_reponses=analyses,
        recommandation=Recommandation(valeur="accepter", argumentaire="Profil solide", references=refs),
        limites=[],
    )
    return cv, echanges, contenu, attendu_pf, attendu_an


def _n(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip().lower()


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(_scenario())
def test_property_25_citations_retenues_proviennent_de_leurs_sources(sc):
    """Feature: rh-du-futur-recrutement, Property 25: Les citations retenues proviennent de leurs sources."""
    cv, echanges, contenu, attendu_pf, attendu_an = sc
    transcription = "\n".join(e.reponse for e in echanges)
    reponse = {e.question_id: e.reponse for e in echanges}
    questions = {e.question_id: e.question for e in echanges}

    res, avert = valider_evaluation(contenu, cv, echanges, [], questions)

    # Points forts : chaque citation retenue figure dans sa source déclarée.
    for pf in res.points_forts:
        source = cv if pf.source == "cv" else transcription
        assert _n(pf.citation) in _n(source)
    retenus = [pf for pf, ok in zip(contenu.points_forts, attendu_pf) if ok]
    assert [(p.source, p.citation) for p in res.points_forts] == [(p.source, p.citation) for p in retenus]

    # Analyses : une par question ; citation retenue présente dans la réponse de sa question.
    assert [a.question_id for a in res.analyse_reponses] == [e.question_id for e in echanges]
    for a, orig, ok in zip(res.analyse_reponses, contenu.analyse_reponses, attendu_an):
        if a.citation:
            assert _n(a.citation) in _n(reponse[a.question_id])
        if ok:
            assert a.citation == orig.citation and a.resume == orig.resume
        else:
            assert a.citation is None and a.adequation == "non_precisee"  # neutralisée

    # Un avertissement par retrait, présent dans les limites.
    nb_pf_retires = attendu_pf.count(False)
    nb_an_retires = attendu_an.count(False)
    assert sum("point fort a été retiré" in w for w in avert) == nb_pf_retires
    assert sum("citation de l'analyse" in w for w in avert) == nb_an_retires
    for w in avert:
        assert res.nb_elements_ecartes == len(avert) and res.avertissements

    # Éléments dépendant exclusivement d'une citation retirée : références nettoyées.
    for r in res.recommandation.references:
        if r.type == "point_fort":
            assert r.index < len(res.points_forts)
        elif r.type == "analyse_reponse":
            assert attendu_an[r.index]  # jamais une analyse neutralisée
    if not res.points_forts and not any(attendu_an):
        assert res.recommandation.valeur == "approfondir"
        assert res.niveau_confiance == "faible"
        assert res.recommandation.references == []


def test_citation_cv_declaree_entretien_rejetee():
    cv = "python docker [MASQUÉ] linux"
    echanges = [EchangeTranscrit("q0", "Q ?", "equipe projet agile")]
    contenu = EvaluationContenu(
        score_global=50, niveau_confiance="moyen",
        points_forts=[PointFort(texte="Atout", source="entretien", citation="docker [MASQUÉ]")],
        recommandation=Recommandation(valeur="accepter", argumentaire="ok", references=[]),
    )
    res, avert = valider_evaluation(contenu, cv, echanges, [], {"q0": "Q ?"})
    assert res.points_forts == []
    assert any("point fort a été retiré" in w for w in res.avertissements)
    _ = uuid4
