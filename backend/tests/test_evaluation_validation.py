"""Tests de la post-validation de l'évaluation finale (tâche 21.2, exigences 24, 23.9, 4.3)."""

from __future__ import annotations

import inspect
from uuid import uuid4

from app.models.schemas import (
    AnalyseReponse,
    CompetenceManquante,
    EvaluationContenu,
    PointFort,
    Recommandation,
    ReferenceElement,
)
from app.services import evaluation_finale
from app.services.evaluation_finale import (
    CritereEvaluation,
    EchangeTranscrit,
    valider_evaluation,
)

CV = "Développeur Python chez [MASQUÉ] pendant cinq ans. Maîtrise de FastAPI et PostgreSQL."
ECH = [
    EchangeTranscrit("q1", "Quelle est votre disponibilité ?", "Je suis disponible dès le premier mars."),
    EchangeTranscrit("q2", "Quel salaire visez-vous ?", "Je vise environ quarante mille euros."),
]
QUESTIONS = {"q1": "Quelle est votre disponibilité ?", "q2": "Quel salaire visez-vous ?"}
CRIT = CritereEvaluation(id=uuid4(), libelle="Python", niveau="obligatoire", code="python")


def _pf(citation="Maîtrise de FastAPI", source="cv", texte="Connaît FastAPI"):
    return PointFort(texte=texte, source=source, citation=citation)


def _an(qid, citation=None, resume="Réponse claire.", **kw):
    return AnalyseReponse(
        question_id=qid, question=QUESTIONS.get(qid, "?"), resume=resume,
        adequation="adequate", citation=citation, **kw,
    )


def _reco(refs=None):
    return Recommandation(
        valeur="accepter", argumentaire="Profil cohérent.",
        references=refs if refs is not None else [ReferenceElement(type="point_fort", index=0)],
    )


def _contenu(**kw):
    base = dict(
        score_global=70, niveau_confiance="moyen", points_forts=[_pf()],
        competences_manquantes=[], analyse_reponses=[_an("q1"), _an("q2")],
        recommandation=_reco(), limites=[],
    )
    base.update(kw)
    return EvaluationContenu(**base)


def _run(contenu, **kw):
    return valider_evaluation(contenu, CV, ECH, [CRIT], kw.pop("questions", QUESTIONS), **kw)


def test_contenu_valide_inchange():
    res, av = _run(_contenu())
    assert av == [] and res.limites == []
    assert len(res.points_forts) == 1 and len(res.analyse_reponses) == 2
    assert res.recommandation.valeur == "accepter"


def test_citation_fabriquee_retiree_avec_avertissement():
    c = _contenu(points_forts=[_pf("Expert Kubernetes certifié"), _pf()],
                 recommandation=_reco([ReferenceElement(type="point_fort", index=1)]))
    res, av = _run(c)
    assert len(res.points_forts) == 1 and res.points_forts[0].citation == "Maîtrise de FastAPI"
    assert av and res.nb_elements_ecartes == len(av) and res.avertissements
    # l'indice de la référence suit le retrait
    assert res.recommandation.references[0].index == 0
    assert res.recommandation.valeur == "accepter"


def test_citation_entretien_verifiee_contre_transcription():
    c = _contenu(points_forts=[_pf("disponible dès le premier mars", "entretien"),
                               _pf("disponible dès le premier mars", "cv")])
    res, _ = _run(c)
    assert len(res.points_forts) == 1 and res.points_forts[0].source == "entretien"


def test_citation_analyse_fabriquee_remplace_par_neutre():
    c = _contenu(analyse_reponses=[_an("q1", citation="Je parle douze langues"), _an("q2")])
    res, av = _run(c)
    assert res.analyse_reponses[0].resume == "Réponse non analysée."
    assert res.analyse_reponses[0].citation is None and av


def test_citation_contenant_masque_acceptee():
    c = _contenu(points_forts=[_pf("Python chez [MASQUÉ] pendant cinq ans")])
    res, av = _run(c)
    assert len(res.points_forts) == 1 and av == []


def test_score_hors_bornes_borne():
    for brut, attendu in ((150, 100), (-20, 0)):
        c = _contenu().model_copy(update={"score_global": brut})
        res, av = _run(c)
        assert res.score_global == attendu and isinstance(res.score_global, int) and av


def test_doublons_et_question_inconnue():
    c = _contenu(analyse_reponses=[_an("q1"), _an("q1", resume="Autre."), _an("zzz"), _an("q2")])
    res, av = _run(c)
    assert [a.question_id for a in res.analyse_reponses] == ["q1", "q2"]
    assert res.analyse_reponses[0].resume == "Réponse claire."
    assert len(av) == 2


def test_analyse_manquante_completee():
    res, av = _run(_contenu(analyse_reponses=[_an("q2")]))
    assert [a.question_id for a in res.analyse_reponses] == ["q1", "q2"]
    assert res.analyse_reponses[0].adequation == "non_precisee" and av


def test_competence_non_referencee_retiree_et_referencee_gardee():
    inconnue = CompetenceManquante(critere_id=uuid4(), critere_libelle="Kubernetes", explication="Absent.")
    par_id = CompetenceManquante(critere_id=CRIT.id, critere_libelle="x", explication="Non démontré.")
    par_libelle = CompetenceManquante(critere_id=uuid4(), critere_libelle="python", explication="Peu clair.")
    res, av = _run(_contenu(competences_manquantes=[inconnue, par_id, par_libelle]))
    assert len(res.competences_manquantes) == 2 and len(av) == 1
    assert all(str(c.critere_id) == str(CRIT.id) and c.critere_libelle == "Python"
               for c in res.competences_manquantes)


def test_recommandation_sans_reference_devient_approfondir():
    res, av = _run(_contenu(recommandation=_reco([])))
    assert res.recommandation.valeur == "approfondir"
    assert res.niveau_confiance == "faible" and av


def test_recommandation_referencant_element_retire_devient_approfondir():
    c = _contenu(points_forts=[_pf("citation inventée")])
    res, _ = _run(c)
    assert res.recommandation.valeur == "approfondir" and res.niveau_confiance == "faible"


def test_identite_et_sensible_remplaces_par_avertissement():
    c = _contenu(
        points_forts=[_pf(texte="Contactez jean@exemple.fr")],
        analyse_reponses=[_an("q1", resume="Dupont est disponible."), _an("q2", vigilance="Appeler le 06 12 34 56 78")],
        recommandation=Recommandation(
            valeur="accepter", argumentaire="Candidat plutôt jeune, âgé de 34 ans.",
            references=[ReferenceElement(type="analyse_reponse", index=1)]),
        limites=["Probablement enceinte", "Données partielles"],
    )
    res, av = _run(c, noms=["Marie Dupont"])
    assert res.points_forts == []
    assert res.analyse_reponses[0].resume == "Réponse non analysée."
    assert res.analyse_reponses[1].vigilance is None
    assert res.recommandation.argumentaire == "[contenu retiré]"
    assert "Données partielles" in res.limites and "Probablement enceinte" not in res.limites
    texte = " ".join(res.limites) + res.recommandation.argumentaire
    for interdit in ("jean@", "Dupont", "06 12", "enceinte", "34 ans"):
        assert interdit not in texte
    assert len(av) >= 5


def test_experience_en_annees_nest_pas_un_age():
    c = _contenu(analyse_reponses=[_an("q1", resume="Il a 10 ans d'expérience."), _an("q2")])
    res, av = _run(c)
    assert res.analyse_reponses[0].resume == "Il a 10 ans d'expérience." and av == []


def test_purete_entrees_non_modifiees():
    c = _contenu(points_forts=[_pf("inventée"), _pf()], analyse_reponses=[_an("q1"), _an("q1"), _an("zz")],
                 recommandation=_reco([]), limites=["ok"])
    avant = c.model_dump()
    echanges = list(ECH)
    criteres = [CRIT]
    questions = dict(QUESTIONS)
    res, _ = valider_evaluation(c, CV, echanges, criteres, questions)
    assert c.model_dump() == avant
    assert echanges == ECH and criteres == [CRIT] and questions == QUESTIONS
    assert res is not c and res.limites is not c.limites


def test_signature_sans_verdict_ni_statuts():
    params = set(inspect.signature(valider_evaluation).parameters)
    assert params == {"contenu", "texte_anonymise", "echanges", "criteres", "questions_posees", "noms"}
    src = inspect.getsource(valider_evaluation)
    for mot in ("Verdict", "Alerte", "statut", "session", "commit"):
        assert mot not in src
    assert evaluation_finale.valider_evaluation is valider_evaluation
