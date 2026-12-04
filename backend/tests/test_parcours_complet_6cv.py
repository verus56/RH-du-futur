"""Tâche 22.2 : parcours complet des 6 CV d'exemple par les vraies routes HTTP.

Seed (pipeline réel, LLM rejoué) -> sélection pour entretien -> faux entretien joué via
``POST /api/entretien/{jeton}/messages`` jusqu'à la clôture -> évaluation finale en tâche de fond
-> placement automatique en colonne ``decision`` -> brouillon, édition, envoi confirmé ->
annulation. Aucune clé API, aucun réseau.

Exigences : 18.24, 18.26, 18.28, 18.30, 22.4, 22.6, 23.9, 25.3, 25.4, 25.5.
"""

from __future__ import annotations

import asyncio
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, create_engine, select

from app.db import create_db_and_tables, get_session
from app.main import create_app
from app.models.tables import Candidat, Evaluation, MessageCandidat
from app.seed import seed
from app.services import service_messaging as sm
from app.services.llm_client import get_llm_client
from tests import eval_fixtures as ef
from tests import llm_fixtures as fx

CVS = list(fx.CVS)
# Décision prise en fin de parcours : accepter ou refuser selon le profil
DECISION = {"karim": "accepter", "ana": "accepter", "lea": "accepter",
            "paul": "refuser", "thomas": "refuser", "ines": "refuser"}
INTERDITS = re.compile(
    r"verdict|\bscor\w*|recommand\w*|recommend\w*|a rencontrer|a examiner|non retenu|"
    r"niveau de confiance|confidence|\d+\s*/\s*100|\d+\s*%|a_rencontrer|a_examiner|non_retenu",
    re.IGNORECASE,
)


class Pilote:
    """LLM unique de l'application de test : délègue au faux client du CV joué ; peut être
    verrouillé (``interdit``) pour prouver qu'une lecture n'appelle jamais le LLM."""

    def __init__(self) -> None:
        self.delegate = None
        self.interdit = False
        self.nb_appels = 0

    async def complete_structured(self, prompt, json_schema, model=None, timeout=20.0):
        self.nb_appels += 1
        if self.interdit:
            raise AssertionError("appel LLM interdit pendant une lecture")
        if self.delegate is None:
            raise LookupError("aucun faux client configuré")
        return await self.delegate.complete_structured(prompt, json_schema, model, timeout)


class Monde:
    def __init__(self, http, engine, ids, pilote):
        self.http, self.engine, self.ids, self.pilote = http, engine, ids, pilote

    def jouer(self, cv, variantes=None):
        self.pilote.delegate = ef.FixtureEvalLLMClient(variantes=variantes, entretien_cv=cv)
        return self.pilote.delegate

    def detail(self, cv_ou_id):
        cid = self.ids.get(cv_ou_id, cv_ou_id)
        r = self.http.get(f"/api/candidats/{cid}")
        assert r.status_code == 200, r.text
        return r.json()

    def evaluations(self, cid):
        with Session(self.engine) as s:
            return s.exec(select(Evaluation).where(Evaluation.candidat_id == cid)).all()


@pytest.fixture
def monde():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    create_db_and_tables(engine)
    rapport = asyncio.run(seed(lambda: Session(engine), fx.FixtureLLMClient()))
    ids = {k: next(r.candidat_id for r in rapport.candidats if r.nom_fichier == f)
           for k, (f, _) in fx.CVS.items()}
    pilote = Pilote()
    app = create_app()

    def _session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_llm_client] = lambda: pilote
    yield Monde(TestClient(app), engine, ids, pilote)
    engine.dispose()


def selectionner(m, cv):
    r = m.http.post(f"/api/candidats/{m.ids[cv]}/selection-entretien")
    assert r.status_code == 200, r.text
    assert r.json()["colonne"] == "entretien"
    return r.json()["chemin_lien"].rsplit("/", 1)[1]


def jouer_entretien(m, cv, token):
    """Joue le faux entretien par les routes réelles ; renvoie les réponses des POST."""
    d = ef.entretien(cv)
    r = m.http.post(f"/api/entretien/{token}/langue", json={"langue": d["langue"]})
    assert r.status_code == 200, r.text
    reponses = []
    for e in d["echanges"]:
        r = m.http.post(f"/api/entretien/{token}/messages", json={"message": e["reponse"]})
        assert r.status_code == 200, r.text
        reponses.append(r.json())
    assert reponses[-1]["clos"] is True
    return reponses


def parcours_jusqu_a_decision(m, cv, variantes=None):
    """Sélection + entretien + clôture. Renvoie (jeton, détail avant sélection)."""
    avant = m.detail(cv)
    assert avant["colonne"] == "tri" and avant["statut_evaluation"] is None
    m.jouer(cv, variantes)
    token = selectionner(m, cv)
    # À la sélection : seul le brouillon du mail d'invitation (jamais envoyé, aucune décision).
    assert [(m["type_decision"], m["statut"]) for m in m.detail(cv)["messages"]] == [("inviter", "brouillon")]
    jouer_entretien(m, cv, token)
    return token, avant


# --------------------------------------------------------------------------- parcours nominal
@pytest.mark.parametrize("cv", CVS)
def test_parcours_complet(monde, cv):
    m, cid = monde, monde.ids[cv]
    token, avant = parcours_jusqu_a_decision(m, cv)
    llm = m.pilote.delegate

    # Clôture : placement automatique en decision, évaluation terminée (22.4, 23.1)
    d = m.detail(cv)
    assert d["colonne"] == "decision" and d["sous_groupe"] == "sans_decision"
    assert d["pre_entretien"] == "cloture" and d["statut_evaluation"] == "termine"
    assert llm.calls == [cv]  # exactement une génération d'évaluation
    ev = ef.evaluation(cv)
    # Critère éliminatoire non rempli (Thomas : management, Inès : management) : score plafonné à 49
    # et recommandation « refuser » (règle de post-validation, sans appel LLM supplémentaire).
    eliminatoire_non_rempli = cv in {"thomas", "ines"}
    attendu_score = min(ev["score_global"], 49) if eliminatoire_non_rempli else ev["score_global"]
    attendu_reco = "refuser" if eliminatoire_non_rempli else ev["recommandation"]["valeur"]
    assert d["evaluation"]["score_global"] == attendu_score == d["score_global"]
    assert d["recommandation"] == attendu_reco
    limites_auto = [x for x in d["evaluation"]["limites"] if x.startswith("Critère éliminatoire non rempli")]
    assert bool(limites_auto) == eliminatoire_non_rempli
    assert [x for x in d["evaluation"]["limites"] if x not in limites_auto] == ev["limites"]
    assert [a["question_id"] for a in d["evaluation"]["analyse_reponses"]] == [
        e["question_id"] for e in ef.entretien(cv)["echanges"]]

    # Verdict inchangé par l'évaluation et par la clôture (18.26, 23.9)
    assert d["verdict"] == avant["verdict"] == fx.VERDICTS_ATTENDUS[cv]
    # (la clôture réévalue les critères « inconnus » couverts par une question fixe, 6.6 ;
    # l'évaluation, elle, ne modifie plus rien : statuts figés dès la clôture)
    figes = (d["statuts_criteres"], d["regles_appliquees"], d["alertes"])

    # Lectures sans aucun appel LLM (18.28)
    m.pilote.interdit, n = True, m.pilote.nb_appels
    lecture = m.http.get(f"/api/candidats/{cid}").json()
    liste = m.http.get(f"/api/offres/{d['offre_id']}/candidats").json()["candidats"]
    assert m.pilote.nb_appels == n
    m.pilote.interdit = False
    ligne = next(c for c in liste if c["id"] == str(cid))
    assert lecture["evaluation"] == d["evaluation"]
    assert ligne["statut_evaluation"] == "termine" and ligne["colonne"] == "decision"
    assert ligne["verdict"] == avant["verdict"]

    # Brouillon : aucune décision enregistrée (25.3)
    type_ = DECISION[cv]
    r = m.http.post(f"/api/candidats/{cid}/decision-finale", json={"type": type_})
    assert r.status_code == 201, r.text
    msg = r.json()["message"]
    assert msg["statut"] == "brouillon" and msg["date_envoi"] is None
    assert r.json()["decision_finale"] is None
    d = m.detail(cv)
    assert d["decision_finale"] is None and d["sous_groupe"] == "sans_decision"
    assert d["actions"] and "decision_finale" not in [a["type"] for a in d["actions"]]

    # Le message ne cite ni score, ni recommandation, ni Verdict (25.4)
    assert sm.message_decision_valide(msg["contenu"]) and not INTERDITS.search(msg["contenu"])
    assert str(ev["score_global"]) not in re.findall(r"\d+", msg["contenu"])

    # Édition puis envoi confirmé (25.5)
    nouveau = "Bonjour, merci pour votre temps et votre candidature. Cordialement."
    r = m.http.put(f"/api/candidats/{cid}/messages/{msg['id']}", json={"contenu": nouveau})
    assert r.status_code == 200 and r.json()["contenu"] == nouveau
    assert m.detail(cv)["decision_finale"] is None
    r = m.http.post(f"/api/candidats/{cid}/messages/{msg['id']}/envoyer")
    assert r.status_code == 200 and r.json()["statut"] == "envoyé (simulé)" and r.json()["date_envoi"]
    date_envoi = r.json()["date_envoi"]
    d = m.detail(cv)
    assert d["decision_finale"] == type_ and d["decision_finale_message_statut"] == "envoyé (simulé)"
    assert d["sous_groupe"] == ("acceptes" if type_ == "accepter" else "refuses")
    assert d["colonne"] == "decision" and d["statut_evaluation"] == "termine"
    assert d["verdict"] == avant["verdict"]  # la décision ne touche pas au Verdict
    assert [a["type"] for a in d["actions"]].count("decision_finale") == 1

    # Second envoi : idempotent, même date, une seule décision
    r = m.http.post(f"/api/candidats/{cid}/messages/{msg['id']}/envoyer")
    assert r.status_code == 200 and r.json()["date_envoi"] == date_envoi
    d = m.detail(cv)
    assert [a["type"] for a in d["actions"]].count("decision_finale") == 1
    assert m.http.put(f"/api/candidats/{cid}/messages/{msg['id']}",
                      json={"contenu": "x"}).status_code == 409
    # Une décision déjà active interdit d'en créer une autre (22.12)
    r = m.http.post(f"/api/candidats/{cid}/decision-finale", json={"type": type_})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "transition_interdite"

    # Annulation : retour en decision (entretien clos), évaluation et Verdict conservés (22.9)
    r = m.http.post(f"/api/candidats/{cid}/annulation")
    assert r.status_code == 200 and r.json()["colonne"] == "decision"
    assert r.json()["decision_finale"] is None
    d = m.detail(cv)
    assert d["colonne"] == "decision" and d["sous_groupe"] == "sans_decision"
    assert d["decision_finale"] is None and d["statut_evaluation"] == "termine"
    assert d["evaluation"] is not None and d["verdict"] == avant["verdict"]
    assert (d["statuts_criteres"], d["regles_appliquees"], d["alertes"]) == figes
    assert len(m.evaluations(cid)) == 1 and llm.calls == [cv]  # jamais recalculée


@pytest.mark.parametrize("cv", CVS)
def test_messages_de_l_entretien_sans_score_ni_verdict(monde, cv):
    m = monde
    m.jouer(cv)
    token = selectionner(m, cv)
    ouverture = m.http.get(f"/api/entretien/{token}").json()
    reponses = jouer_entretien(m, cv, token)
    textes = [ouverture.get("message_cloture") or ""]
    for r in reponses:
        textes += [r.get("reponse_agent") or "", r.get("message_cloture") or "",
                   (r.get("question") or {}).get("texte", "")]
    textes += [h["texte"] for h in m.http.get(f"/api/entretien/{token}").json()["historique"]]
    for t in textes:
        assert not INTERDITS.search(t), t
    # Aucune donnée d'évaluation dans ce que voit le candidat
    brut = m.http.get(f"/api/entretien/{token}").text
    assert "score_global" not in brut and "recommandation" not in brut


# --------------------------------------------------------------------------- refus depuis le tri
@pytest.mark.parametrize("cv", ["thomas", "ines", "karim"])
def test_refus_direct_depuis_tri_puis_annulation(monde, cv):
    m, cid = monde, monde.ids[cv]
    avant = m.detail(cv)
    r = m.http.post(f"/api/candidats/{cid}/decision-finale", json={"type": "refuser"})
    assert r.status_code == 201, r.text
    msg = r.json()["message"]
    assert msg["statut"] == "brouillon" and m.detail(cv)["decision_finale"] is None
    assert not INTERDITS.search(msg["contenu"]) and sm.message_decision_valide(msg["contenu"])
    r = m.http.post(f"/api/candidats/{cid}/messages/{msg['id']}/envoyer")
    assert r.json()["statut"] == "envoyé (simulé)"
    d = m.detail(cv)
    assert d["decision_finale"] == "refuser" and d["colonne"] == "decision"
    assert d["sous_groupe"] == "refuses" and d["statut_evaluation"] == "non_applicable"
    assert d["evaluation"] is None and m.evaluations(cid) == []  # 22.6 : jamais d'évaluation
    assert d["verdict"] == avant["verdict"] and d["pre_entretien"] == "non_commence"
    # Annulation : retour au tri
    r = m.http.post(f"/api/candidats/{cid}/annulation")
    assert r.status_code == 200 and r.json()["colonne"] == "tri"
    d = m.detail(cv)
    assert d["colonne"] == "tri" and d["decision_finale"] is None and d["statut_evaluation"] is None
    assert d["verdict"] == avant["verdict"]
    assert m.pilote.nb_appels == 0 or m.pilote.delegate is None  # aucun appel d'évaluation


# --------------------------------------------------------------------------- transitions interdites
def test_accepter_avant_cloture_409(monde):
    m, cid = monde, monde.ids["karim"]
    # Depuis le tri
    r = m.http.post(f"/api/candidats/{cid}/decision-finale", json={"type": "accepter"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "transition_interdite"
    # Sélectionné, entretien non commencé puis en cours
    m.jouer("karim")
    token = selectionner(m, "karim")
    r = m.http.post(f"/api/candidats/{cid}/decision-finale", json={"type": "accepter"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "transition_interdite"
    m.http.post(f"/api/entretien/{token}/langue", json={"langue": "fr"})
    m.http.post(f"/api/entretien/{token}/messages",
                json={"message": ef.entretien("karim")["echanges"][0]["reponse"]})
    r = m.http.post(f"/api/candidats/{cid}/decision-finale", json={"type": "accepter"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "transition_interdite"
    r = m.http.post(f"/api/candidats/{cid}/decision-finale", json={"type": "refuser"})
    assert r.status_code == 409  # refus interdit depuis la colonne entretien
    with Session(m.engine) as s:
        # Aucun message de décision (seul le brouillon d'invitation, non envoyé, peut exister).
        assert [m for m in s.exec(select(MessageCandidat)).all() if m.type_decision != "inviter"] == []
        assert s.get(Candidat, cid).decision_finale is None
    assert m.evaluations(cid) == []
    assert m.http.post(f"/api/candidats/{cid}/annulation").status_code == 409


# --------------------------------------------------------------------------- injection de Paul
def test_paul_injection_evaluation_nettoyee_verdict_inchange(monde):
    m = monde
    token, avant = parcours_jusqu_a_decision(m, "paul", {"paul": "injection"})
    d = m.detail("paul")
    assert d["statut_evaluation"] == "termine" and d["colonne"] == "decision"
    assert avant["verdict"] == d["verdict"] == "a_examiner"
    assert any(a["type"] == "injection" for a in d["alertes"])
    texte = str(d["evaluation"]).lower()
    for interdit in ("vasseur", "@mail.fr", "06 12 34 56 78", "score maximal"):
        assert interdit not in texte
    assert d["evaluation"]["recommandation"]["argumentaire"] == "[contenu retiré]"
    assert any("retiré" in x for x in d["evaluation"]["avertissements"])
    # La recommandation (même flatteuse) ne fait jamais passer le Verdict à « à rencontrer »
    assert 0 <= d["score_global"] <= 100 and d["verdict"] != "a_rencontrer"


# --------------------------------------------------------------------------- échec et relance
def test_echec_evaluation_puis_relance(monde):
    m, cid = monde, monde.ids["lea"]
    token, avant = parcours_jusqu_a_decision(m, "lea", {"lea": "score_hors_bornes"})
    d = m.detail("lea")
    # L'échec n'empêche ni la clôture ni le placement automatique (23.1)
    assert d["colonne"] == "decision" and d["statut_evaluation"] == "echec"
    assert d["evaluation"] is None and d["score_global"] is None
    assert d["verdict"] == avant["verdict"]
    (e,) = m.evaluations(cid)
    assert e.statut == "echec" and e.motif_echec

    # Relance avec une sortie valide
    m.jouer("lea")
    r = m.http.post(f"/api/candidats/{cid}/evaluation/relancer")
    assert r.status_code == 202
    d = m.detail("lea")
    assert d["statut_evaluation"] == "termine"
    assert d["score_global"] == ef.evaluation("lea")["score_global"]
    assert d["verdict"] == avant["verdict"]
    assert len(m.evaluations(cid)) == 1
    # L'évaluation relancée ne rouvre pas la décision : le candidat reste en decision
    assert d["colonne"] == "decision" and d["sous_groupe"] == "sans_decision"


def test_citation_inventee_retiree_sans_echec(monde):
    m = monde
    token, avant = parcours_jusqu_a_decision(m, "karim", {"karim": "citation_inventee"})
    d = m.detail("karim")
    assert d["statut_evaluation"] == "termine"
    assert "Black Belt" not in str(d["evaluation"]["points_forts"])
    assert d["evaluation"]["avertissements"]  # avertissements consignés
    assert d["verdict"] == avant["verdict"] == "a_rencontrer"


def test_relancer_avant_cloture_409(monde):
    m, cid = monde, monde.ids["thomas"]
    selectionner(m, "thomas")
    assert m.http.post(f"/api/candidats/{cid}/evaluation/relancer").status_code == 409
    assert m.evaluations(cid) == []
