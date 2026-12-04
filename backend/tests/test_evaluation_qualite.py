"""Qualité de l'évaluation finale : régénération corrective, regroupement des avertissements,
libellés humains à la place des identifiants internes, vérification souple des citations.

LLM factice uniquement (aucun réseau).
"""
from __future__ import annotations

import asyncio

import pytest

from app.models.schemas import EvaluationContenu
from app.services import evaluation_finale as ef
from app.services.verificateur_citations import verifie

CV = (
    "Responsable d'entrepôt logistique\n"
    "Direction d'un site de 35 000 m² approvisionnant 85 magasins, 45 collaborateurs\n"
    "Systèmes : SAP EWM (key user puis référent site), Excel avancé, Power BI\n"
    "Langues : anglais courant (TOEIC 905)\n"
)
QUESTIONS = {
    "disponibilite": "Quand seriez-vous disponible pour prendre ce poste ?",
    "perso_1": "Comment gérez-vous un pic d'activité ?",
    "perso_2": "Comment mesurez-vous la sécurité ?",
}
ECH = [
    ef.EchangeTranscrit("disponibilite", QUESTIONS["disponibilite"], "Disponible dans deux mois."),
    ef.EchangeTranscrit("perso_1", QUESTIONS["perso_1"], "J'organise des équipes de renfort."),
    ef.EchangeTranscrit("perso_2", QUESTIONS["perso_2"], "Je suis le taux de fréquence chaque mois."),
]


def _an(qid, citation=None, resume="Réponse claire."):
    return {"question_id": qid, "question": QUESTIONS[qid], "resume": resume,
            "adequation": "adequate", "vigilance": None, "citation": citation}


def _contenu(points_forts, analyses, **kw):
    base = {
        "score_global": 70, "niveau_confiance": "moyen",
        "points_forts": points_forts, "competences_manquantes": [],
        "analyse_reponses": analyses,
        "recommandation": {"valeur": "approfondir", "argumentaire": "Éléments à approfondir.",
                           "references": [{"type": "point_fort", "index": 0}]},
        "limites": ["Peu d'éléments chiffrés."],
    }
    base.update(kw)
    return base


def _pf(texte, citation, source="cv"):
    return {"texte": texte, "source": source, "citation": citation}


BON = _contenu(
    [_pf("Maîtrise d'Excel", "Excel avancé"), _pf("Direction de site", "45 collaborateurs"),
     _pf("Anglais courant", "anglais courant (TOEIC 905)")],
    [_an("disponibilite", "deux mois"), _an("perso_1", "équipes de renfort"),
     _an("perso_2", "taux de fréquence")],
)
# Citations reconstruites (non contiguës) + analyses en double : plus du tiers écarté
MAUVAIS = _contenu(
    [_pf("Excel", "Systèmes : Excel avancé"), _pf("Power BI", "Systèmes : Power BI"),
     _pf("Sécurité", "culture sécurité renforcée"), _pf("Anglais courant", "anglais courant (TOEIC 905)")],
    [_an("disponibilite", "dans deux mois"), _an("disponibilite", "deux mois"),
     _an("perso_1", "pic géré avec brio"), _an("perso_2", "taux de fréquence"),
     _an("perso_2", "taux de fréquence")],
)


class ScriptLLM:
    def __init__(self, *sorties):
        self.sorties = list(sorties)
        self.prompts: list[str] = []

    async def complete_structured(self, prompt, json_schema, model=None, timeout=20.0):
        self.prompts.append(prompt)
        s = self.sorties.pop(0)
        if isinstance(s, Exception):
            raise s
        return s


def _run(llm, **kw):
    return asyncio.run(ef.generer_et_valider(CV, ECH, QUESTIONS, [], llm, **kw))


# --------------------------------------------------------------------------- régénération
def test_bonne_sortie_un_seul_appel_sans_avertissement():
    llm = ScriptLLM(BON)
    res = _run(llm)
    assert len(llm.prompts) == 1
    assert res.avertissements == [] and res.nb_elements_ecartes == 0
    assert res.limites == ["Peu d'éléments chiffrés."]


def test_plus_du_tiers_ecarte_declenche_une_regeneration_et_garde_la_meilleure():
    llm = ScriptLLM(MAUVAIS, BON)
    res = _run(llm)
    assert len(llm.prompts) == 2
    assert "CORRECTION" in llm.prompts[1] and "Systèmes : Excel avancé" in llm.prompts[1]
    assert "CORRECTION" not in llm.prompts[0]
    assert len(res.points_forts) == 3 and res.avertissements == []  # le résultat retenu est le second


def test_une_seule_regeneration_meme_si_la_seconde_est_mauvaise_aussi():
    llm = ScriptLLM(MAUVAIS, MAUVAIS)
    _run(llm)
    assert len(llm.prompts) == 2


def test_seconde_generation_pire_garde_la_premiere():
    pire = _contenu([_pf("x", "inventé 1"), _pf("y", "inventé 2")], [_an("perso_1", "inventé 3")])
    llm = ScriptLLM(MAUVAIS, pire)
    res = _run(llm)
    # premier résultat : 1 point fort (anglais) + 3 analyses retenues > second (0 retenu)
    assert len(res.points_forts) == 1 and len(llm.prompts) == 2


def test_echec_de_la_regeneration_conserve_le_premier_resultat():
    llm = ScriptLLM(MAUVAIS, RuntimeError("réseau"), RuntimeError("réseau"))
    res = _run(llm)
    assert len(res.points_forts) == 1 and res.nb_elements_ecartes > 0


def test_cle_absente_pendant_la_regeneration_est_propagee():
    from app.services.llm_client import LLMApiKeyMissingError

    llm = ScriptLLM(MAUVAIS, LLMApiKeyMissingError("MISTRAL_API_KEY"))
    with pytest.raises(LLMApiKeyMissingError):
        _run(llm)


def test_seuil_exactement_un_tiers_ne_regenere_pas():
    # 6 éléments (3 pf + 3 analyses), 2 écartés = exactement 1/3 : pas de régénération
    c = _contenu(
        [_pf("a", "Excel avancé"), _pf("b", "inventé"), _pf("c", "Power BI")],
        [_an("disponibilite", "deux mois"), _an("perso_1", "inventé"), _an("perso_2", "taux de fréquence")],
    )
    llm = ScriptLLM(c)
    _run(llm)
    assert len(llm.prompts) == 1


def test_avertissements_dedoublonnes_et_comptes():
    llm = ScriptLLM(MAUVAIS, MAUVAIS)
    res = _run(llm)
    assert len(set(res.avertissements)) == len(res.avertissements)
    assert res.nb_elements_ecartes >= len(res.avertissements)
    assert any("(×" in a for a in res.avertissements)  # répétition regroupée
    # les avertissements ne polluent plus les limites rédigées par le LLM
    assert res.limites == ["Peu d'éléments chiffrés."]


def test_aucun_identifiant_interne_dans_les_champs_ecrits():
    llm = ScriptLLM(MAUVAIS, MAUVAIS)
    res = _run(llm)
    texte = " ".join(
        res.avertissements + res.limites + [res.recommandation.argumentaire]
        + [a.resume for a in res.analyse_reponses] + [p.texte for p in res.points_forts]
    )
    assert "perso_" not in texte and "disponibilite" not in texte


def test_schema_llm_n_expose_pas_les_champs_calcules():
    schema = EvaluationContenu.model_json_schema()
    assert "avertissements" not in schema["properties"] and "nb_elements_ecartes" not in schema["properties"]
    assert set(schema["required"]) == set(schema["properties"])


# --------------------------------------------------------------------------- libellés humains
@pytest.mark.parametrize(
    "brut, attendu",
    [
        ("La question perso_2 est incomprise.", "La question personnalisée 2 est incomprise."),
        ("Réponse à perso_1 absente.", "Réponse à la question personnalisée 1 absente."),
        ("Voir la question disponibilite.", "Voir la question sur la disponibilité."),
        ("niveau_anglais insuffisant", "la question sur le niveau d'anglais insuffisant"),
        ("Rien à remplacer ici.", "Rien à remplacer ici."),
        ("Cette perso_10 est vide", "Cette la question personnalisée 10 est vide"),
    ],
)
def test_humaniser_texte(brut, attendu):
    out = ef.humaniser_texte(brut, QUESTIONS)
    if "perso_10" in brut:
        assert "perso_10" not in out and "question personnalisée 10" in out
    else:
        assert out == attendu


def test_humaniser_ne_touche_pas_aux_citations():
    c = EvaluationContenu.model_validate(
        _contenu([_pf("x perso_1", "Excel avancé")], [_an("perso_1", "équipes de renfort")])
    )
    h = ef.humaniser_contenu(c, QUESTIONS)
    assert h.points_forts[0].texte == "x la question personnalisée 1"
    assert h.analyse_reponses[0].citation == "équipes de renfort"


# --------------------------------------------------------------------------- vérification souple
@pytest.mark.parametrize(
    "citation",
    [
        "« Excel avancé »",
        "excel avancé power bi",  # virgule absente de la citation
        "Excel avancé, Power BI.",
        "SAP EWM — key user puis référent site",
        "\u201cdirection d'un site de 35 000 m²\u201d",
        "…45 collaborateurs",  # troncature en début
        "Direction d'un site de 35 000 m² approvisionnant...",  # troncature en fin
    ],
)
def test_citations_souples_acceptees(citation):
    assert verifie(citation, CV)


@pytest.mark.parametrize(
    "citation",
    [
        "Direction d'un site … 45 collaborateurs",  # ellipse interne : relierait des passages éloignés
        "Responsable d'entrepôt ... Power BI",
        "Direction ... Excel avancé",
        "Systèmes : Oracle WMS",
        "Excel avancé et Python",
        "...",
        "« »",
        "Excel avancé # Power BI",
    ],
)
def test_citations_non_contigues_ou_absentes_refusees(citation):
    assert not verifie(citation, CV)
