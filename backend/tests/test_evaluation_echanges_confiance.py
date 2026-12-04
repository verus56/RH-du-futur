"""Évaluation finale : un seul échange par question (réponse reformulée) et plafond de confiance."""

from types import SimpleNamespace

import pytest

from app.models.schemas import AnalyseReponse
from app.services.evaluation_finale import _confiance_plafonnee, echanges_depuis

QUESTIONS = {"disponibilite": "Quand êtes-vous disponible ?", "mobilite": "Êtes-vous mobile ?"}


def _echange(qid: str, texte: str) -> SimpleNamespace:
    return SimpleNamespace(question_id=qid, transcript=texte)


def _analyse(adequation: str, qid: str = "q") -> AnalyseReponse:
    return AnalyseReponse(question_id=qid, question="Question ?", resume="Résumé.", adequation=adequation)


def test_reformulation_ne_transmet_que_la_derniere_reponse():
    echanges = [
        _echange("disponibilite", "Dans un mois."),
        _echange("mobilite", "Peut-être, ça dépend."),  # ambiguë, reformulée
        _echange("mobilite", "Oui, je suis mobile."),  # réponse retenue
    ]
    resultat = echanges_depuis(echanges, QUESTIONS)
    assert [(e.question_id, e.reponse) for e in resultat] == [
        ("disponibilite", "Dans un mois."),
        ("mobilite", "Oui, je suis mobile."),
    ]


def test_question_sans_reformulation_inchangee():
    echanges = [_echange("disponibilite", "Dans un mois."), _echange("mobilite", "Oui.")]
    resultat = echanges_depuis(echanges, QUESTIONS)
    assert [e.question_id for e in resultat] == ["disponibilite", "mobilite"]


def test_question_inconnue_ignoree():
    echanges = [_echange("inconnue", "texte"), _echange("mobilite", "Oui.")]
    assert [e.question_id for e in echanges_depuis(echanges, QUESTIONS)] == ["mobilite"]


def test_confiance_eleve_gardee_sans_reponse_non_precisee():
    analyses = [_analyse("adequate"), _analyse("partielle")]
    assert _confiance_plafonnee("eleve", analyses) == "eleve"


def test_une_reponse_non_precisee_plafonne_a_moyen():
    analyses = [_analyse("adequate"), _analyse("adequate"), _analyse("non_precisee")]
    assert _confiance_plafonnee("eleve", analyses) == "moyen"


def test_moitie_non_precisee_donne_faible():
    analyses = [_analyse("adequate"), _analyse("non_precisee")]
    assert _confiance_plafonnee("eleve", analyses) == "faible"


def test_reponse_insuffisante_plafonne_a_moyen():
    analyses = [_analyse("adequate"), _analyse("adequate"), _analyse("insuffisante")]
    assert _confiance_plafonnee("eleve", analyses) == "moyen"


def test_moitie_insuffisante_ou_non_precisee_donne_faible():
    analyses = [_analyse("insuffisante"), _analyse("non_precisee"), _analyse("adequate")]
    assert _confiance_plafonnee("eleve", analyses) == "faible"


def _contenu_eleve(score: int):
    from app.models.schemas import EvaluationContenu, Recommandation

    return EvaluationContenu(
        score_global=score,
        niveau_confiance="eleve",
        recommandation=Recommandation(valeur="accepter", argumentaire="Profil solide."),
    )


def test_eliminatoire_non_rempli_plafonne_le_score_et_refuse():
    from app.services.evaluation_finale import SCORE_PLAFOND_ELIMINATOIRE_NON_REMPLI, CritereEvaluation, valider_evaluation

    criteres = [
        CritereEvaluation(id="c1", libelle="Management", niveau="eliminatoire", statut="non_rempli"),
        CritereEvaluation(id="c2", libelle="WMS", niveau="eliminatoire", statut="rempli"),
    ]
    valide, _ = valider_evaluation(_contenu_eleve(90), "CV", [], criteres, [])
    assert valide.score_global == SCORE_PLAFOND_ELIMINATOIRE_NON_REMPLI
    assert valide.recommandation.valeur == "refuser"
    assert any("Management" in lim for lim in valide.limites)


def test_eliminatoire_seulement_partiel_pas_de_plafond():
    from app.services.evaluation_finale import CritereEvaluation, valider_evaluation

    criteres = [CritereEvaluation(id="c1", libelle="Management", niveau="eliminatoire", statut="partiel")]
    valide, _ = valider_evaluation(_contenu_eleve(90), "CV", [], criteres, [])
    assert valide.score_global == 90
    assert valide.recommandation.valeur != "refuser"


def test_moyen_ou_faible_jamais_releve():
    analyses = [_analyse("adequate"), _analyse("non_precisee"), _analyse("adequate")]
    assert _confiance_plafonnee("faible", analyses) == "faible"
    assert _confiance_plafonnee("moyen", analyses) == "moyen"


@pytest.mark.parametrize("niveau", ["faible", "moyen", "eleve"])
def test_sans_analyse_le_niveau_est_inchange(niveau):
    assert _confiance_plafonnee(niveau, []) == niveau
