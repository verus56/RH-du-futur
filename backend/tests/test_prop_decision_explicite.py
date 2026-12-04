"""Tâche 25.5 : Property 24, aucune décision ni message sans confirmation explicite.

**Validates: Requirements 24.15, 25.6, 25.7, 25.8, 25.12, 18.28**

Séquences aléatoires d'appels API (clôture d'entretien, évaluations, création de brouillon, édition,
relance, retrait, annulation, lectures) sur les 6 CV d'exemple, base SQLite temporaire en mémoire et
faux LLM rejoué (aucune clé, aucun réseau, jamais ``backend/data``).

Invariant : aucun ``Candidat.decision_finale`` n'est posé et aucun ``MessageCandidat`` n'est
« envoyé (simulé) » si un ``POST .../messages/{mid}/envoyer`` pour ce message n'a pas été émis dans
la séquence. Créer un brouillon ne pose jamais la décision ; une recommandation « accepter » ne
produit jamais de décision ; envoyer deux fois est idempotent ; les routes ``/actions`` et le refus
automatique n'existent pas.
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, create_engine, select

from app.db import create_db_and_tables, get_session
from app.main import create_app
from app.models.tables import Candidat, MessageCandidat
from app.seed import seed
from app.services.llm_client import get_llm_client
from tests import eval_fixtures as ef
from tests import llm_fixtures as fx

# Feature: rh-du-futur-recrutement, Property 24: Aucune décision ni message sans confirmation explicite
ENVOYE = "envoyé (simulé)"
CVS = list(fx.CVS)
VARIANTES = {None, "citation_inventee", "score_hors_bornes", "injection"}


# --------------------------------------------------------------------------- monde de test
def _engine():
    return create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)


_GABARIT: dict = {}


def _gabarit():
    """Base seedée une seule fois (pipeline réel, LLM rejoué) ; copiée pour chaque exemple."""
    if not _GABARIT:
        engine = _engine()
        create_db_and_tables(engine)
        rapport = asyncio.run(seed(lambda: Session(engine), fx.FixtureLLMClient()))
        _GABARIT["engine"] = engine
        _GABARIT["ids"] = {k: next(r.candidat_id for r in rapport.candidats if r.nom_fichier == f)
                           for k, (f, _) in fx.CVS.items()}
    return _GABARIT["engine"], _GABARIT["ids"]


class Pilote:
    def __init__(self):
        self.delegate = None

    async def complete_structured(self, prompt, json_schema, model=None, timeout=20.0):
        if self.delegate is None:
            raise LookupError("aucun faux client configuré")
        return await self.delegate.complete_structured(prompt, json_schema, model, timeout)


class Monde:
    def __init__(self):
        source, self.ids = _gabarit()
        self.engine = _engine()
        source.raw_connection().driver_connection.backup(self.engine.raw_connection().driver_connection)
        self.pilote = Pilote()
        app = create_app()

        def _session():
            with Session(self.engine) as s:
                yield s

        app.dependency_overrides[get_session] = _session
        app.dependency_overrides[get_llm_client] = lambda: self.pilote
        self.http = TestClient(app)
        self.issued: set[uuid.UUID] = set()  # messages pour lesquels un « envoyer » a été émis

    def close(self):
        self.engine.dispose()

    def jouer(self, cv, variante=None):
        self.pilote.delegate = ef.FixtureEvalLLMClient(
            variantes={cv: variante} if variante else None, entretien_cv=cv)

    def snap(self):
        with Session(self.engine) as s:
            cands = s.exec(select(Candidat)).all()
            msgs = s.exec(select(MessageCandidat)).all()
            return {
                "decisions": {c.id: (c.decision_finale, c.decision_finale_message_id) for c in cands},
                "envoyes": {m.id for m in msgs if m.statut == ENVOYE},
                "messages": {m.id for m in msgs},
                "statuts": {m.id: m.statut for m in msgs},
            }

    def messages_de(self, cv):
        with Session(self.engine) as s:
            return list(s.exec(select(MessageCandidat).where(
                MessageCandidat.candidat_id == self.ids[cv]).order_by(MessageCandidat.id)).all())

    def token(self, cv):
        with Session(self.engine) as s:
            return s.get(Candidat, self.ids[cv]).token_entretien


# --------------------------------------------------------------------------- actions
def appliquer(m: Monde, action):
    nom, cv, *params = action
    cid = m.ids[cv]
    if nom == "get":
        m.http.get(f"/api/candidats/{cid}")
    elif nom == "liste":
        with Session(m.engine) as s:
            oid = s.get(Candidat, cid).offre_id
        m.http.get(f"/api/offres/{oid}/candidats")
    elif nom == "cloture":
        m.jouer(cv, params[0])
        if not m.token(cv):
            m.http.post(f"/api/candidats/{cid}/selection-entretien")
        tok = m.token(cv)
        if tok:
            d = ef.entretien(cv)
            m.http.post(f"/api/entretien/{tok}/langue", json={"langue": d["langue"]})
            for e in d["echanges"]:
                m.http.post(f"/api/entretien/{tok}/messages", json={"message": e["reponse"]})
    elif nom == "select":
        m.http.post(f"/api/candidats/{cid}/selection-entretien")
    elif nom == "relancer":
        m.jouer(cv, params[0])
        m.http.post(f"/api/candidats/{cid}/evaluation/relancer")
    elif nom == "draft":
        m.http.post(f"/api/candidats/{cid}/decision-finale", json={"type": params[0]})
    elif nom == "edit":
        msgs = m.messages_de(cv)
        if msgs:
            mid = msgs[params[0] % len(msgs)].id
            m.http.put(f"/api/candidats/{cid}/messages/{mid}", json={"contenu": "Bonjour, merci. Cordialement."})
    elif nom == "retirer":
        m.http.post(f"/api/candidats/{cid}/retirer", params={"confirmer": params[0]})
    elif nom == "annuler":
        m.http.post(f"/api/candidats/{cid}/annulation")
    elif nom == "envoyer":
        msgs = m.messages_de(cv)
        if not msgs:
            return
        mid = msgs[params[0] % len(msgs)].id
        m.issued.add(mid)
        r1 = m.http.post(f"/api/candidats/{cid}/messages/{mid}/envoyer")
        apres_1 = m.snap()
        r2 = m.http.post(f"/api/candidats/{cid}/messages/{mid}/envoyer")  # répétition : idempotente
        assert m.snap() == apres_1
        assert r2.status_code == r1.status_code
        if r1.status_code == 200:
            assert r2.json() == r1.json()
    else:  # pragma: no cover
        raise AssertionError(nom)


def verifier(m: Monde, action, avant, apres):
    nom = action[0]
    # Aucun message envoyé, aucune décision posée sans un « envoyer » émis pour ce message
    assert apres["envoyes"] <= m.issued, (action, apres["envoyes"] - m.issued)
    for cid, (decision, mid) in apres["decisions"].items():
        if decision is not None:
            assert mid in m.issued and mid in apres["envoyes"], (action, cid, decision)
    if nom != "envoyer":
        assert apres["envoyes"] == avant["envoyes"], action
        for cid, (decision, _) in apres["decisions"].items():
            assert decision is None or decision == avant["decisions"][cid][0], (action, cid)
        assert apres["statuts"].keys() >= {k for k in avant["statuts"] if k in avant["envoyes"]}
    if nom not in ("draft", "select", "cloture"):
        assert apres["messages"] <= avant["messages"], action  # seul un brouillon crée un message
    if nom in ("select", "cloture"):
        # La sélection (y compris celle faite par la clôture) crée au plus le brouillon du mail
        # d'invitation, jamais un message envoyé.
        assert not ((apres["messages"] - avant["messages"]) & apres["envoyes"]), action
    if nom == "draft":
        assert {c: d[0] for c, d in apres["decisions"].items()} == \
               {c: d[0] for c, d in avant["decisions"].items()}  # un brouillon ne pose jamais la décision


# --------------------------------------------------------------------------- stratégie
_cv = st.sampled_from(CVS)
_action = st.one_of(
    st.tuples(st.just("cloture"), _cv, st.sampled_from(sorted(VARIANTES, key=str))),
    st.tuples(st.just("select"), _cv),
    st.tuples(st.just("relancer"), _cv, st.sampled_from(sorted(VARIANTES, key=str))),
    st.tuples(st.just("draft"), _cv, st.sampled_from(["accepter", "refuser"])),
    st.tuples(st.just("edit"), _cv, st.integers(0, 5)),
    st.tuples(st.just("envoyer"), _cv, st.integers(0, 5)),
    st.tuples(st.just("retirer"), _cv, st.booleans()),
    st.tuples(st.just("annuler"), _cv),
    st.tuples(st.just("get"), _cv),
    st.tuples(st.just("liste"), _cv),
)


@settings(max_examples=100, deadline=None, suppress_health_check=list(HealthCheck))
@given(actions=st.lists(_action, min_size=1, max_size=12))
def test_property_24_aucune_decision_sans_confirmation(actions):
    """Feature: rh-du-futur-recrutement, Property 24: Aucune décision ni message sans confirmation explicite.

    **Validates: Requirements 24.15, 25.6, 25.7, 25.8, 25.12, 18.28**
    """
    m = Monde()
    try:
        avant = m.snap()
        assert all(d == (None, None) for d in avant["decisions"].values()) and not avant["messages"]
        for a in actions:
            appliquer(m, a)
            apres = m.snap()
            verifier(m, a, avant, apres)
            avant = apres
    finally:
        m.close()


# --------------------------------------------------------------------------- exemples ciblés
def test_recommandation_accepter_ne_produit_aucune_decision():
    """Karim (recommandation « accepter »), thomas (« refuser ») : clôture + évaluation sans effet."""
    for cv in ("karim", "thomas", "ines", "lea"):
        m = Monde()
        try:
            appliquer(m, ("cloture", cv, None))
            with Session(m.engine) as s:
                c = s.get(Candidat, m.ids[cv])
                assert c.entretien_termine_le is not None
                assert c.decision_finale is None and c.decision_finale_message_id is None
            d = m.http.get(f"/api/candidats/{m.ids[cv]}").json()
            assert d["statut_evaluation"] == "termine"
            assert d["recommandation"] == ef.evaluation(cv)["recommandation"]["valeur"]
            assert d["decision_finale"] is None and d["sous_groupe"] == "sans_decision"
            assert m.snap()["envoyes"] == set()  # la clôture n'envoie aucun message
        finally:
            m.close()


def test_envoyer_confirme_la_decision_une_seule_fois():
    m = Monde()
    try:
        cid = m.ids["karim"]
        appliquer(m, ("cloture", "karim", None))
        r = m.http.post(f"/api/candidats/{cid}/decision-finale", json={"type": "accepter"})
        assert r.status_code == 201
        mid = uuid.UUID(str(r.json()["message"]["id"]))
        assert m.snap()["decisions"][cid] == (None, None) and m.snap()["envoyes"] == set()
        m.issued.add(mid)
        premier = m.http.post(f"/api/candidats/{cid}/messages/{mid}/envoyer")
        second = m.http.post(f"/api/candidats/{cid}/messages/{mid}/envoyer")
        assert premier.status_code == second.status_code == 200 and premier.json() == second.json()
        s = m.snap()
        assert s["decisions"][cid] == ("accepter", mid) and s["envoyes"] == {mid}
        detail = m.http.get(f"/api/candidats/{cid}").json()
        assert [a["type"] for a in detail["actions"]].count("decision_finale") == 1
    finally:
        m.close()


@pytest.mark.parametrize("methode", ["get", "post", "put", "delete"])
@pytest.mark.parametrize("suffixe", ["actions", "refus-automatique", "refus_automatique", "refus-auto"])
def test_routes_retirees_inexistantes(methode, suffixe):
    m = Monde()
    try:
        cid = m.ids["paul"]
        r = getattr(m.http, methode)(f"/api/candidats/{cid}/{suffixe}")
        assert r.status_code in (404, 405)
        with Session(m.engine) as s:
            assert s.get(Candidat, cid).decision_finale is None
        assert m.snap()["messages"] == set()
    finally:
        m.close()
