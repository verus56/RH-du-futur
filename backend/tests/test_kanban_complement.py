"""Complément 20.5 : table (colonne, action) via HTTP, révocation, Verdict inchangé.

Valide : exigences 22.1, 22.2, 22.5-22.9, 22.12, 18.30. Bases SQLite en mémoire, LLM rejoué.
"""

from datetime import datetime, timezone

import pytest
from sqlmodel import Session

from app.models.tables import EchangeEntretien
from app.services.llm_client import LLMUnavailableError, ReplayLLMClient

from test_kanban_transitions import Ctx, _code, _v

NOW = datetime(2026, 1, 10, 12, 0, tzinfo=timezone.utc)

# Etats représentatifs de chaque colonne / sous-état : (kwargs candidat, echanges)
ETATS = {
    "tri": ({}, 0),
    "tri_en_cours": ({"etat_traitement": "en_cours", "verdict": None}, 0),
    "entretien": ({"selection_entretien_le": NOW}, 0),
    "entretien_demarre": ({"selection_entretien_le": NOW}, 1),
    "decision_sans": ({"selection_entretien_le": NOW, "entretien_termine_le": NOW}, 1),
    "decision_acceptes": (
        {"selection_entretien_le": NOW, "entretien_termine_le": NOW, "decision_finale": "accepter"}, 1),
    "decision_refuses_clos": (
        {"selection_entretien_le": NOW, "entretien_termine_le": NOW, "decision_finale": "refuser"}, 1),
    "decision_refuses_direct": ({"decision_finale": "refuser"}, 0),
}

# action -> état -> statut HTTP attendu (None = 409 transition_interdite, "conf" = 409 confirmation_requise)
OK, KO, CONF = "ok", "ko", "conf"
TABLE = {
    "selection": dict(tri=200, tri_en_cours=KO, entretien=KO, entretien_demarre=KO, decision_sans=KO,
                      decision_acceptes=KO, decision_refuses_clos=KO, decision_refuses_direct=KO),
    "retirer": dict(tri=KO, tri_en_cours=KO, entretien=200, entretien_demarre=CONF, decision_sans=KO,
                    decision_acceptes=KO, decision_refuses_clos=KO, decision_refuses_direct=KO),
    "accepter": dict(tri=KO, tri_en_cours=KO, entretien=KO, entretien_demarre=KO, decision_sans=201,
                     decision_acceptes=KO, decision_refuses_clos=KO, decision_refuses_direct=KO),
    "refuser": dict(tri=201, tri_en_cours=201, entretien=KO, entretien_demarre=KO, decision_sans=201,
                    decision_acceptes=KO, decision_refuses_clos=KO, decision_refuses_direct=KO),
    "annuler": dict(tri=KO, tri_en_cours=KO, entretien=KO, entretien_demarre=KO, decision_sans=KO,
                    decision_acceptes=200, decision_refuses_clos=200, decision_refuses_direct=200),
}


def _appel(ctx, cid, action):
    if action == "selection":
        return ctx.http.post(f"/api/candidats/{cid}/selection-entretien")
    if action == "retirer":
        return ctx.http.post(f"/api/candidats/{cid}/retirer")
    if action in ("accepter", "refuser"):
        return ctx.http.post(f"/api/candidats/{cid}/decision-finale", json={"type": action})
    return ctx.http.post(f"/api/candidats/{cid}/annulation")


@pytest.mark.parametrize("action", list(TABLE))
@pytest.mark.parametrize("etat", list(ETATS))
def test_table_complete_colonne_action(etat, action):
    ctx = Ctx(ReplayLLMClient(structured=[LLMUnavailableError("down")] * 3))
    kw, nb = ETATS[etat]
    cid = ctx.add(**kw)
    if nb:
        with Session(ctx.engine) as s:
            s.add(EchangeEntretien(candidat_id=cid, question_id="q1", transcript="t", input_mode="text"))
            s.commit()
    attendu = TABLE[action][etat]
    avant = ctx.get(cid)
    r = _appel(ctx, cid, action)
    if attendu in (200, 201):
        assert r.status_code == attendu, r.text
    else:
        assert r.status_code == 409, r.text
        assert _code(r) == ("confirmation_requise" if attendu == CONF else "transition_interdite")
        # Refus : aucune mutation, aucune action enregistrée
        apres = ctx.get(cid)
        assert apres.selection_entretien_le == avant.selection_entretien_le
        assert apres.token_entretien == avant.token_entretien
        assert apres.decision_finale == avant.decision_finale
        assert ctx.actions(cid) == [] and ctx.messages(cid) == []


def test_retrait_demarre_confirmer_faux_explicite_puis_vrai():
    ctx = Ctx(ReplayLLMClient(structured=[]))
    cid = ctx.add()
    ctx.http.post(f"/api/candidats/{cid}/selection-entretien")
    with Session(ctx.engine) as s:
        s.add(EchangeEntretien(candidat_id=cid, question_id="q1", transcript="t", input_mode="voice"))
        s.commit()
    r = ctx.http.post(f"/api/candidats/{cid}/retirer", json={"confirmer": False})
    assert r.status_code == 409 and _code(r) == "confirmation_requise"
    assert ctx.get(cid).selection_entretien_le is not None
    r = ctx.http.post(f"/api/candidats/{cid}/retirer", json={"confirmer": True})
    assert r.status_code == 200 and r.json()["colonne"] == "tri"
    assert ctx.actions(cid) == ["selection_entretien", "retrait_selection"]


def test_revocation_lien_get_entretien_identique_au_jeton_inconnu():
    ctx = Ctx(ReplayLLMClient(structured=[]))
    cid = ctx.add()
    ctx.http.post(f"/api/candidats/{cid}/selection-entretien")
    token = ctx.get(cid).token_entretien
    assert ctx.http.get(f"/api/entretien/{token}").status_code == 200
    ctx.http.post(f"/api/candidats/{cid}/retirer")
    inconnu = ctx.http.get("/api/entretien/jeton-inexistant-abc")
    revoque = ctx.http.get(f"/api/entretien/{token}")
    assert revoque.status_code == inconnu.status_code == 404
    assert revoque.json() == inconnu.json()
    assert revoque.text == inconnu.text


@pytest.mark.parametrize("verdict", ["a_rencontrer", "a_examiner", "non_retenu"])
def test_verdict_inchange_apres_selection_et_retrait(verdict):
    ctx = Ctx(ReplayLLMClient(structured=[]))
    cid = ctx.add(verdict=_v(verdict))
    avant = ctx.get(cid).verdict.model_dump()
    ctx.http.post(f"/api/candidats/{cid}/selection-entretien")
    assert ctx.get(cid).verdict.model_dump() == avant
    assert ctx.http.get(f"/api/candidats/{cid}").json()["verdict"] == verdict
    ctx.http.post(f"/api/candidats/{cid}/retirer")
    c = ctx.get(cid)
    assert c.verdict.model_dump() == avant
    assert ctx.http.get(f"/api/candidats/{cid}").json()["colonne"] == "tri"


def test_non_retenu_selectionne_apparait_en_entretien_avec_verdict_non_retenu():
    ctx = Ctx(ReplayLLMClient(structured=[]))
    cid = ctx.add(verdict=_v("non_retenu"))
    r = ctx.http.post(f"/api/candidats/{cid}/selection-entretien")
    assert r.json()["colonne"] == "entretien" and r.json()["sous_groupe"] is None
    d = ctx.http.get(f"/api/candidats/{cid}").json()
    assert d["colonne"] == "entretien" and d["verdict"] == "non_retenu"


@pytest.mark.parametrize(
    "etat,colonne,sous_groupe",
    [("decision_acceptes", "decision", "sans_decision"),
     ("decision_refuses_clos", "decision", "sans_decision"),
     ("decision_refuses_direct", "tri", "a_rencontrer")],
)
def test_annulation_placement_selon_cloture(etat, colonne, sous_groupe):
    ctx = Ctx(ReplayLLMClient(structured=[]))
    kw, _ = ETATS[etat]
    cid = ctx.add(**kw)
    r = ctx.http.post(f"/api/candidats/{cid}/annulation")
    assert r.status_code == 200
    assert r.json()["colonne"] == colonne and r.json()["sous_groupe"] == sous_groupe
    assert ctx.get(cid).decision_finale is None
