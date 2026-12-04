"""Champs Kanban des endpoints de liste et de détail (tâche 20.2 ; exigences 21, 24, 25)."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.db import get_session
from app.main import create_app
from app.models.schemas import EvaluationContenu, Recommandation, VerdictResult
from app.models.tables import Candidat, EchangeEntretien, Evaluation, MessageCandidat, Offre
from app.services.llm_client import get_llm_client

NOW = datetime(2026, 1, 10, 12, 0, tzinfo=timezone.utc)


class LLMInterdit:
    def __getattr__(self, name):
        raise AssertionError(f"Appel LLM interdit sur GET ({name})")


def _v(verdict):
    return VerdictResult(verdict=verdict, motif_principal="m")


@pytest.fixture
def ctx():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    ids = {}
    with Session(engine) as s:
        offre = Offre(texte_annonce="x", criteres_valides=True)
        s.add(offre)

        def add(nom, **kw):
            c = Candidat(offre_id=offre.id, nom_fichier=nom, **{"etat_traitement": "termine", **kw})
            s.add(c)
            ids[nom] = c.id
            return c

        add("tri_rencontrer", verdict=_v("a_rencontrer"))
        add("tri_nonretenu", verdict=_v("non_retenu"))
        add("tri_sans", etat_traitement="en_cours")
        add("entretien_invite", verdict=_v("a_rencontrer"), selection_entretien_le=NOW,
            token_entretien="tok", token_expire_le=NOW + timedelta(days=30))
        e = add("entretien_encours", verdict=_v("a_examiner"), selection_entretien_le=NOW)
        s.add(EchangeEntretien(candidat_id=e.id, question_id="q1", transcript="t", input_mode="text"))
        c_ev = add("decision_sans", verdict=_v("a_rencontrer"), selection_entretien_le=NOW,
                   entretien_termine_le=NOW)
        s.add(Evaluation(
            candidat_id=c_ev.id, statut="termine",
            contenu=EvaluationContenu(
                score_global=72, niveau_confiance="moyen",
                recommandation=Recommandation(valeur="approfondir", argumentaire="a")),
            modele="modele-test", calculee_le=NOW))
        msg = MessageCandidat(candidat_id=c_ev.id, contenu="ok", statut="envoyé (simulé)", date_envoi=NOW)
        s.add(msg)
        add("decision_acceptee", verdict=_v("a_rencontrer"), selection_entretien_le=NOW,
            entretien_termine_le=NOW, decision_finale="accepter", decision_finale_message_id=msg.id)
        add("decision_refus_direct", verdict=_v("non_retenu"), decision_finale="refuser")
        s.commit()
        ids["offre"] = offre.id
    app = create_app()

    def _session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_llm_client] = lambda: LLMInterdit()
    return TestClient(app), ids


def _liste(client, ids, **params):
    r = client.get(f"/api/offres/{ids['offre']}/candidats", params=params)
    assert r.status_code == 200
    return r.json()


def test_colonnes_sous_groupes_et_compteurs(ctx):
    client, ids = ctx
    data = _liste(client, ids)
    par_nom = {c["nom_fichier"]: c for c in data["candidats"]}
    attendu = {
        "tri_rencontrer": ("tri", "a_rencontrer"),
        "tri_nonretenu": ("tri", "non_retenu"),
        "tri_sans": ("tri", "sans_verdict"),
        "entretien_invite": ("entretien", None),
        "entretien_encours": ("entretien", None),
        "decision_sans": ("decision", "sans_decision"),
        "decision_acceptee": ("decision", "acceptes"),
        "decision_refus_direct": ("decision", "refuses"),
    }
    for nom, (col, sg) in attendu.items():
        assert (par_nom[nom]["colonne"], par_nom[nom]["sous_groupe"]) == (col, sg), nom
    assert data["compteurs_colonnes"] == {"tri": 3, "entretien": 2, "decision": 3}
    assert data["compteurs_sous_groupes"]["tri.sans_verdict"] == 1
    assert data["compteurs_sous_groupes"]["decision.acceptes"] == 1
    assert data["compteurs"]["a_rencontrer"] == 4  # champs hérités conservés


def test_filtre_colonne_ne_change_pas_les_compteurs(ctx):
    client, ids = ctx
    data = _liste(client, ids, colonne="decision")
    assert data["total"] == 3
    assert {c["colonne"] for c in data["candidats"]} == {"decision"}
    assert data["compteurs_colonnes"]["tri"] == 3
    assert _liste(client, ids, colonne="entretien", sous_groupe="x")["total"] == 0


def test_champs_entretien_evaluation_et_decision(ctx):
    client, ids = ctx
    par_nom = {c["nom_fichier"]: c for c in _liste(client, ids)["candidats"]}
    inv = par_nom["entretien_invite"]
    assert inv["pre_entretien"] == "non_commence" and inv["etat_pre_entretien"] == "invite"
    assert inv["selection_entretien_le"] and inv["invitation_le"].startswith("2026-01-10")
    assert inv["lien_expire_le"].startswith("2026-02-09")
    assert inv["lien_pre_entretien"] == "/entretien/tok"
    assert all(c["lien_pre_entretien"] is None for n, c in par_nom.items() if n != "entretien_invite")
    assert par_nom["entretien_encours"]["pre_entretien"] == "en_cours"
    assert par_nom["entretien_encours"]["etat_pre_entretien"] == "en_cours"
    ev = par_nom["decision_sans"]
    assert ev["pre_entretien"] == "cloture" and ev["statut_evaluation"] == "termine"
    assert (ev["score_global"], ev["niveau_confiance"], ev["recommandation"]) == (72, "moyen", "approfondir")
    assert ev["verdict"] == "a_rencontrer" and ev["decision_finale"] is None
    acc = par_nom["decision_acceptee"]
    assert acc["decision_finale"] == "accepter"
    assert acc["decision_finale_message_statut"] == "envoyé (simulé)"
    assert acc["statut_evaluation"] is None and acc["score_global"] is None
    assert par_nom["decision_refus_direct"]["statut_evaluation"] == "non_applicable"
    assert par_nom["tri_rencontrer"]["decision_finale_message_statut"] is None


def test_detail_contient_evaluation_complete(ctx):
    client, ids = ctx
    d = client.get(f"/api/candidats/{ids['decision_sans']}").json()
    assert d["colonne"] == "decision" and d["evaluation"]["score_global"] == 72
    assert d["evaluation"]["recommandation"]["valeur"] == "approfondir"
    assert d["evaluation_modele"] == "modele-test" and d["evaluation_calculee_le"] is not None
    assert d["evaluation_motif_echec"] is None and d["evaluation_version_precedente"] is None
    sans = client.get(f"/api/candidats/{ids['tri_rencontrer']}").json()
    assert sans["evaluation"] is None and sans["colonne"] == "tri"
    assert sans["evaluation_modele"] is None
    assert sans["messages"] == [] and "etat_pre_entretien" in sans
