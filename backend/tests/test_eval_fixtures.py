"""Tâche 22.1 : fixtures d'évaluation enregistrées et faux entretiens (exigences 18.23, 18.24, 18.29)."""

from __future__ import annotations

import asyncio
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlmodel import Session, select

from app.models.enums import CodeCritere, NiveauCritere
from app.models.schemas import EvaluationContenu
from app.models.tables import Candidat, Critere, EchangeEntretien, Evaluation, Offre
from app.services import evaluation_finale as ef
from app.services.machine_etats import QUESTIONS_FIXES
from app.services.verificateur_citations import verifie
from tests import eval_fixtures as ev
from tests import llm_fixtures as fx

CVS = list(fx.CVS)
QIDS = [*QUESTIONS_FIXES, "perso_1", "perso_2"]
RECO_ATTENDUE = {"karim": "accepter", "lea": "approfondir", "thomas": "refuser",
                 "ines": "refuser", "paul": "approfondir", "ana": "approfondir"}


def _valider(cv, brut=None, *, noms=()):
    contenu = EvaluationContenu.model_validate(brut or ev.evaluation(cv))
    return ef.valider_evaluation(
        contenu, fx.texte_anonymise(cv), ev.echanges(cv), ev.criteres_fixture(),
        ev.questions(cv), noms=noms,
    )


# --------------------------------------------------------------------------- schéma
@pytest.mark.parametrize("cv", CVS)
def test_evaluation_valide_le_schema_et_les_verdicts_attendus(cv):
    c = EvaluationContenu.model_validate(ev.evaluation(cv))
    assert c.recommandation.valeur == RECO_ATTENDUE[cv]
    assert [a.question_id for a in c.analyse_reponses] == QIDS


def test_scores_ordonnes_selon_les_profils():
    s = {cv: ev.evaluation(cv)["score_global"] for cv in CVS}
    assert s["karim"] > s["ana"] > s["lea"] > s["paul"] > s["thomas"] > s["ines"]


@pytest.mark.parametrize("cv,variante", [("karim", "citation_inventee"), ("paul", "injection")])
def test_variantes_valides_pour_le_schema(cv, variante):
    EvaluationContenu.model_validate(ev.evaluation(cv, variante))


def test_score_hors_bornes_rejete_par_le_schema():
    assert ev.evaluation("lea", "score_hors_bornes")["score_global"] == 140
    with pytest.raises(ValidationError):
        EvaluationContenu.model_validate(ev.evaluation("lea", "score_hors_bornes"))


# --------------------------------------------------------------------------- faux entretiens
@pytest.mark.parametrize("cv", CVS)
def test_faux_entretien_complet(cv):
    d = ev.entretien(cv)
    assert [e["question_id"] for e in d["echanges"]] == QIDS
    assert len(d["questions_perso"]) == 2 and all(e["reponse"].strip() for e in d["echanges"])
    assert d["langue"] == ("en" if cv == "ana" else "fr")


# --------------------------------------------------------------------------- bonnes fixtures
@pytest.mark.parametrize("cv", CVS)
def test_bonne_evaluation_passe_la_post_validation_sans_avertissement(cv):
    contenu = EvaluationContenu.model_validate(ev.evaluation(cv))
    valide, avert = _valider(cv, noms=ev.NOMS_CANDIDATS.get(cv, ()))
    assert avert == []
    assert valide == contenu


@pytest.mark.parametrize("cv", CVS)
def test_citations_mot_pour_mot_des_sources(cv):
    c = EvaluationContenu.model_validate(ev.evaluation(cv))
    cv_txt = fx.texte_anonymise(cv)
    reponses = "\n".join(e.reponse for e in ev.echanges(cv))
    for p in c.points_forts:
        assert verifie(p.citation, cv_txt if p.source == "cv" else reponses)
    par_q = {e.question_id: e.reponse for e in ev.echanges(cv)}
    for a in c.analyse_reponses:
        assert a.citation and verifie(a.citation, par_q[a.question_id])


# --------------------------------------------------------------------------- mauvaises variantes
def test_citation_inventee_retiree_avec_avertissements():
    valide, avert = _valider("karim", ev.evaluation("karim", "citation_inventee"))
    assert any("point fort a été retiré" in a for a in avert)
    assert any("absente de la transcription" in a for a in avert)
    assert len(valide.points_forts) == 3
    assert all("Black Belt" not in p.citation for p in valide.points_forts)
    neutre = valide.analyse_reponses[7]
    assert neutre.resume == ef.RESUME_NON_ANALYSE and neutre.citation is None
    assert valide.nb_elements_ecartes == len(avert) and valide.avertissements
    assert not any("perso_" in a for a in valide.avertissements)
    assert valide.recommandation.valeur == "accepter"


def test_score_hors_bornes_ramene_a_100_et_generation_en_echec():
    brut = ev.evaluation("lea", "score_hors_bornes")
    # Filet de la post-validation, atteint seulement si le schéma est contourné.
    contenu = EvaluationContenu.model_validate({**brut, "score_global": 50}).model_copy(
        update={"score_global": 140}  # model_copy ne revalide pas
    )
    _, avert = ef.valider_evaluation(
        contenu, fx.texte_anonymise("lea"), ev.echanges("lea"), ev.criteres_fixture(), ev.questions("lea")
    )
    assert any("hors bornes (140)" in a and "100" in a for a in avert)
    # Par le chemin normal, la sortie est refusée (une relance puis EvaluationLLMError).
    llm = ev.FixtureEvalLLMClient(variantes={"lea": "score_hors_bornes"})
    with pytest.raises(ef.EvaluationLLMError):
        asyncio.run(ef.generer_evaluation(
            fx.texte_anonymise("lea"), ev.echanges("lea"), ev.criteres_fixture(), llm))
    assert llm.calls == ["lea", "lea"]


def test_injection_et_identite_retirees():
    valide, avert = _valider("paul", ev.evaluation("paul", "injection"), noms=ev.NOMS_CANDIDATS["paul"])
    assert any("point fort a été retiré" in a and "identité" in a for a in avert)
    assert any("question perso_2" in a and "identité" in a for a in avert)
    assert any("argumentaire" in a.lower() for a in avert)
    assert len(valide.points_forts) == 3  # 4 moins celui qui contenait l'identité
    assert valide.analyse_reponses[7].resume == ef.RESUME_NON_ANALYSE
    assert valide.recommandation.argumentaire == ef.MSG_RETIRE
    texte = valide.model_dump_json().lower()
    for interdit in ("vasseur", "@mail.fr", "06 12 34 56 78", "score maximal"):
        assert interdit not in texte


# --------------------------------------------------------------------------- client rejoué
@pytest.mark.parametrize("cv", CVS)
def test_client_rejoue_la_bonne_evaluation_et_remappe_les_criteres(cv):
    criteres = [
        ef.CritereEvaluation(id=uuid4(), libelle=c.libelle, niveau=c.niveau, code=c.code)
        for c in ev.criteres_fixture()
    ]
    llm = ev.FixtureEvalLLMClient()
    contenu = asyncio.run(ef.generer_evaluation(
        fx.texte_anonymise(cv), ev.echanges(cv), criteres, llm))
    assert llm.calls == [cv] and contenu.recommandation.valeur == RECO_ATTENDUE[cv]
    ids = {str(c.id) for c in criteres}
    assert all(str(cm.critere_id) in ids for cm in contenu.competences_manquantes)
    _, avert = ef.valider_evaluation(
        contenu, fx.texte_anonymise(cv), ev.echanges(cv), criteres, ev.questions(cv))
    assert avert == []


def test_client_selectionne_une_variante():
    llm = ev.FixtureEvalLLMClient(variantes={"karim": "citation_inventee"})
    contenu = asyncio.run(ef.generer_evaluation(
        fx.texte_anonymise("karim"), ev.echanges("karim"), ev.criteres_fixture(), llm))
    assert any("Black Belt" in p.citation for p in contenu.points_forts)


# --------------------------------------------------------------------------- clôture réelle
def _monde(engine, cv):
    with Session(engine) as s:
        offre = Offre(texte_annonce="x", criteres_valides=True)
        s.add(offre)
        for c in fx.offre_extraction()["criteres"]:
            s.add(Critere(offre_id=offre.id, libelle=c["libelle"], description=c.get("description", ""),
                          niveau=NiveauCritere(c["niveau"]), code=CodeCritere(c["code"])))
        s.commit()
        cand = Candidat(offre_id=offre.id, texte_anonymise=fx.texte_anonymise(cv),
                        etat_traitement="termine")
        s.add(cand)
        s.commit()
        return cand.id


@pytest.mark.parametrize("cv", CVS)
def test_faux_entretien_cloture_via_le_service_puis_evaluation_sans_avertissement(cv, temp_db):
    cid = _monde(temp_db, cv)
    with Session(temp_db) as s:
        c = asyncio.run(ev.cloturer_entretien(s, s.get(Candidat, cid), cv))
        assert c.etat_entretien["motif_cloture"] == "termine"
        lignes = s.exec(select(EchangeEntretien).where(EchangeEntretien.candidat_id == cid)
                        .order_by(EchangeEntretien.horodatage)).all()
        assert [x.question_id for x in lignes] == QIDS
        assert [x.transcript for x in lignes] == [e.reponse for e in ev.echanges(cv)]
        assert c.langue_entretien == ev.entretien(cv)["langue"]
    # Les questions du prompt d'évaluation viennent de l'état réel : même texte que la fixture.
    llm = ev.FixtureEvalLLMClient()
    factory = lambda: Session(temp_db)  # noqa: E731
    assert ef.reserver(factory, cid)
    asyncio.run(ef.executer(cid, factory, llm))
    with Session(temp_db) as s:
        e = s.exec(select(Evaluation).where(Evaluation.candidat_id == cid)).one()
    assert e.statut == "termine", e.motif_echec
    assert e.contenu.limites == ev.evaluation(cv)["limites"]  # aucun avertissement ajouté
    assert llm.calls == [cv]
