"""Routes de transition Kanban (tâche 20.3 ; exigences 22 et 25). Base SQLite en mémoire, LLM rejoué."""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from app.db import get_session
from app.main import create_app
from app.models.schemas import VerdictResult
from app.models.tables import ActionRecruteur, Candidat, EchangeEntretien, MessageCandidat, Offre
from app.services import service_messaging as sm
from app.services.llm_client import LLMUnavailableError, ReplayLLMClient, get_llm_client

NOW = datetime(2026, 1, 10, 12, 0, tzinfo=timezone.utc)


def _v(verdict="a_rencontrer"):
    return VerdictResult(verdict=verdict, motif_principal="Équipes de moins de 10 personnes")


class Ctx:
    def __init__(self, llm):
        self.engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        SQLModel.metadata.create_all(self.engine)
        with Session(self.engine) as s:
            o = Offre(texte_annonce="x", criteres_valides=True)
            s.add(o)
            s.commit()
            self.offre = o.id
        app = create_app()

        def _session():
            with Session(self.engine) as s:
                yield s

        app.dependency_overrides[get_session] = _session
        app.dependency_overrides[get_llm_client] = lambda: llm
        self.http = TestClient(app)
        self.llm = llm

    def add(self, **kw):
        with Session(self.engine) as s:
            c = Candidat(offre_id=self.offre, **{"etat_traitement": "termine", "verdict": _v(), **kw})
            s.add(c)
            s.commit()
            return c.id

    def get(self, cid):
        with Session(self.engine) as s:
            return s.get(Candidat, cid)

    def actions(self, cid):
        with Session(self.engine) as s:
            return [a.type for a in s.exec(
                select(ActionRecruteur).where(ActionRecruteur.candidat_id == cid)
                .order_by(ActionRecruteur.date)).all()]

    def messages(self, cid):
        with Session(self.engine) as s:
            return list(s.exec(select(MessageCandidat).where(MessageCandidat.candidat_id == cid)).all())


@pytest.fixture
def ctx():
    return Ctx(ReplayLLMClient(structured=[LLMUnavailableError("down")] * 10))


def _code(r):
    return r.json()["detail"]["code"]


# --------------------------------------------------------------------------- sélection
@pytest.mark.parametrize("verdict", ["a_rencontrer", "a_examiner", "non_retenu"])
def test_selection_tout_verdict_genere_lien_et_garde_le_verdict(ctx, verdict):
    cid = ctx.add(verdict=_v(verdict))
    r = ctx.http.post(f"/api/candidats/{cid}/selection-entretien")
    assert r.status_code == 200, r.text
    assert r.json()["colonne"] == "entretien" and r.json()["chemin_lien"].startswith("/entretien/")
    c = ctx.get(cid)
    assert c.selection_entretien_le and c.token_entretien and c.verdict.verdict == verdict
    assert ctx.actions(cid) == ["selection_entretien"]


def test_selection_refusee_si_en_cours_ou_deja_selectionne(ctx):
    en_cours = ctx.add(etat_traitement="en_cours", verdict=None)
    r = ctx.http.post(f"/api/candidats/{en_cours}/selection-entretien")
    assert r.status_code == 409 and _code(r) == "transition_interdite"
    cid = ctx.add()
    assert ctx.http.post(f"/api/candidats/{cid}/selection-entretien").status_code == 200
    r = ctx.http.post(f"/api/candidats/{cid}/selection-entretien")
    assert r.status_code == 409 and _code(r) == "transition_interdite"
    assert "interdite" in r.json()["detail"]["message"]
    assert ctx.http.post(f"/api/candidats/{cid}/selection-entretien").status_code == 409
    assert ctx.actions(cid) == ["selection_entretien"]


# --------------------------------------------------------------------------- retrait
def test_retrait_revoque_le_lien_et_candidat_obtient_404_generique(ctx):
    cid = ctx.add()
    ctx.http.post(f"/api/candidats/{cid}/selection-entretien")
    token = ctx.get(cid).token_entretien
    inconnu = ctx.http.get("/api/entretien/jeton-inconnu-xyz")
    r = ctx.http.post(f"/api/candidats/{cid}/retirer")
    assert r.status_code == 200 and r.json()["colonne"] == "tri"
    c = ctx.get(cid)
    assert c.token_entretien is None and c.selection_entretien_le is None
    apres = ctx.http.get(f"/api/entretien/{token}")
    assert apres.status_code == 404 and apres.json() == inconnu.json()
    assert ctx.actions(cid) == ["selection_entretien", "retrait_selection"]


def test_retrait_en_cours_exige_confirmation(ctx):
    cid = ctx.add()
    ctx.http.post(f"/api/candidats/{cid}/selection-entretien")
    with Session(ctx.engine) as s:
        s.add(EchangeEntretien(candidat_id=cid, question_id="q1", transcript="t", input_mode="text"))
        s.commit()
    r = ctx.http.post(f"/api/candidats/{cid}/retirer")
    assert r.status_code == 409 and _code(r) == "confirmation_requise"
    assert ctx.get(cid).token_entretien
    r = ctx.http.post(f"/api/candidats/{cid}/retirer", json={"confirmer": True})
    assert r.status_code == 200 and ctx.get(cid).token_entretien is None


def test_retrait_refuse_si_entretien_clos(ctx):
    cid = ctx.add(selection_entretien_le=NOW, entretien_termine_le=NOW, token_entretien="t")
    r = ctx.http.post(f"/api/candidats/{cid}/retirer", json={"confirmer": True})
    assert r.status_code == 409 and _code(r) == "transition_interdite"
    assert ctx.get(cid).token_entretien == "t"


# --------------------------------------------------------------------------- décision finale
def test_decision_sans_confirmation_ne_cree_pas_de_decision(ctx):
    cid = ctx.add(selection_entretien_le=NOW, entretien_termine_le=NOW)
    r = ctx.http.post(f"/api/candidats/{cid}/decision-finale", json={"type": "accepter"})
    assert r.status_code == 201
    assert r.json()["message"]["statut"] == "brouillon"
    c = ctx.get(cid)
    assert c.decision_finale is None and c.decision_finale_le is None
    assert c.decision_finale_message_id is None and ctx.actions(cid) == []
    assert r.json()["colonne"] == "decision" and r.json()["sous_groupe"] == "sans_decision"


def test_confirmation_enregistre_la_decision_et_est_idempotente(ctx):
    cid = ctx.add(selection_entretien_le=NOW, entretien_termine_le=NOW)
    msg = ctx.http.post(f"/api/candidats/{cid}/decision-finale", json={"type": "accepter"}).json()["message"]
    ctx.http.put(f"/api/candidats/{cid}/messages/{msg['id']}", json={"contenu": "Bonjour, texte édité."})
    r = ctx.http.post(f"/api/candidats/{cid}/messages/{msg['id']}/envoyer")
    assert r.status_code == 200 and r.json()["statut"] == "envoyé (simulé)"
    c = ctx.get(cid)
    assert c.decision_finale == "accepter" and c.decision_finale_le
    assert str(c.decision_finale_message_id) == msg["id"]
    date1 = c.decision_finale_le
    r2 = ctx.http.post(f"/api/candidats/{cid}/messages/{msg['id']}/envoyer")
    assert r2.status_code == 200 and r2.json()["date_envoi"] == r.json()["date_envoi"]
    assert ctx.get(cid).decision_finale_le == date1
    assert ctx.actions(cid) == ["decision_finale"]
    assert ctx.messages(cid)[0].contenu == "Bonjour, texte édité."


def test_accepter_refuse_avant_cloture_et_hors_decision(ctx):
    tri = ctx.add()
    entretien = ctx.add(selection_entretien_le=NOW)
    for cid in (tri, entretien):
        r = ctx.http.post(f"/api/candidats/{cid}/decision-finale", json={"type": "accepter"})
        assert r.status_code == 409 and _code(r) == "transition_interdite"
        assert ctx.messages(cid) == []
    r = ctx.http.post(f"/api/candidats/{entretien}/decision-finale", json={"type": "refuser"})
    assert r.status_code == 409 and _code(r) == "transition_interdite"


def test_refus_direct_depuis_tri_puis_annulation_replace_en_tri(ctx):
    cid = ctx.add(verdict=_v("non_retenu"))
    msg = ctx.http.post(f"/api/candidats/{cid}/decision-finale", json={"type": "refuser"}).json()["message"]
    assert ctx.get(cid).decision_finale is None
    ctx.http.post(f"/api/candidats/{cid}/messages/{msg['id']}/envoyer")
    assert ctx.get(cid).decision_finale == "refuser"
    detail = ctx.http.get(f"/api/candidats/{cid}").json()
    assert detail["colonne"] == "decision" and detail["statut_evaluation"] == "non_applicable"
    r = ctx.http.post(f"/api/candidats/{cid}/annulation")
    assert r.status_code == 200 and r.json()["colonne"] == "tri"
    c = ctx.get(cid)
    assert c.decision_finale is None and c.decision_finale_message_id is None
    assert [m.statut for m in ctx.messages(cid)] == ["envoyé (simulé)"]  # historique conservé
    assert ctx.actions(cid) == ["decision_finale", "annulation_decision"]
    # le message déjà envoyé ne recrée pas de décision
    ctx.http.post(f"/api/candidats/{cid}/messages/{msg['id']}/envoyer")
    assert ctx.get(cid).decision_finale is None


def test_annulation_replace_en_decision_si_clos_et_refusee_sans_decision(ctx):
    cid = ctx.add(selection_entretien_le=NOW, entretien_termine_le=NOW)
    r = ctx.http.post(f"/api/candidats/{cid}/annulation")
    assert r.status_code == 409 and _code(r) == "transition_interdite"
    msg = ctx.http.post(f"/api/candidats/{cid}/decision-finale", json={"type": "refuser"}).json()["message"]
    ctx.http.post(f"/api/candidats/{cid}/messages/{msg['id']}/envoyer")
    r = ctx.http.post(f"/api/candidats/{cid}/annulation")
    assert r.status_code == 200 and r.json()["colonne"] == "decision"
    assert r.json()["sous_groupe"] == "sans_decision"


def test_decision_deja_active_refusee(ctx):
    cid = ctx.add(selection_entretien_le=NOW, entretien_termine_le=NOW, decision_finale="accepter")
    r = ctx.http.post(f"/api/candidats/{cid}/decision-finale", json={"type": "refuser"})
    assert r.status_code == 409 and _code(r) == "transition_interdite"


def test_candidat_inconnu_404(ctx):
    r = ctx.http.post("/api/candidats/00000000-0000-0000-0000-000000000000/annulation")
    assert r.status_code == 404


# --------------------------------------------------------------------------- garde de contenu
@pytest.mark.parametrize(
    "texte,valide",
    [
        ("Bonjour, nous souhaitons poursuivre avec vous.", True),
        ("Votre score est de 72/100.", False),
        ("Notre recommandation : approfondir.", False),
        ("Verdict : A rencontrer.", False),
        ("Vous êtes Non retenu.", False),
        ("Your score is high", False),
    ],
)
def test_garde_contenu_message_decision(texte, valide):
    assert sm.message_decision_valide(texte) is valide


@pytest.mark.parametrize("type_,etat", [("accepter", {"selection_entretien_le": NOW, "entretien_termine_le": NOW}),
                                         ("refuser", {})])
def test_llm_non_conforme_repli_sur_gabarit(type_, etat):
    llm = ReplayLLMClient(structured=[{"texte": "Votre score est de 85/100, verdict : à rencontrer."}])
    c = Ctx(llm)
    cid = c.add(**etat)
    r = c.http.post(f"/api/candidats/{cid}/decision-finale", json={"type": type_})
    contenu = r.json()["message"]["contenu"]
    assert sm.message_decision_valide(contenu) and "85" not in contenu
    assert contenu.startswith("Bonjour")


def test_langue_entretien_prioritaire_sur_cv():
    llm = ReplayLLMClient(structured=[LLMUnavailableError("down")])
    c = Ctx(llm)
    cid = c.add(selection_entretien_le=NOW, entretien_termine_le=NOW, langue_entretien="en",
                texte_anonymise="Responsable entrepôt, gestion équipe avec les clients")
    contenu = c.http.post(f"/api/candidats/{cid}/decision-finale", json={"type": "accepter"}).json()[
        "message"]["contenu"]
    assert contenu.startswith("Hello")


def test_message_llm_conforme_conserve():
    llm = ReplayLLMClient(structured=[{"texte": "Bonjour, nous souhaitons poursuivre avec vous."}])
    c = Ctx(llm)
    cid = c.add(selection_entretien_le=NOW, entretien_termine_le=NOW)
    contenu = c.http.post(f"/api/candidats/{cid}/decision-finale", json={"type": "accepter"}).json()[
        "message"]["contenu"]
    assert contenu == "Bonjour, nous souhaitons poursuivre avec vous."
