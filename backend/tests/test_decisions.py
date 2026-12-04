"""Tests ServiceMessaging et routes de décision (fake LLM, TestClient, SQLite mémoire).

Flux courant : ``POST .../decision-finale`` crée un brouillon, ``PUT`` le modifie et
``POST .../messages/{id}/envoyer`` est le seul chemin d'envoi (exigences 9.14, 25.8).
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from app.config import load_settings
from app.db import get_session
from app.main import create_app
from app.models.enums import CodeCritere, NiveauCritere, StatutCritere
from app.models.schemas import StatutCritereResultat, VerdictResult
from app.models.tables import ActionRecruteur, Candidat, Critere, MessageCandidat, Offre
from app.services import service_entretien as svc
from app.services import service_messaging as sm
from app.services.llm_client import LLMUnavailableError, ReplayLLMClient, get_llm_client

TEXTE_REFUS = ("Bonjour, nous ne pouvons donner suite : équipes de moins de 10 personnes. "
               "Une relecture humaine est possible sur demande.")


def build(llm: ReplayLLMClient):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        offre = Offre(texte_annonce="x", criteres_valides=True)
        s.add(offre)
        crit = Critere(offre_id=offre.id, libelle="Management", niveau=NiveauCritere.ELIMINATOIRE,
                       code=CodeCritere.MANAGEMENT)
        s.add(crit)
        rejete = Candidat(
            offre_id=offre.id, nom_fichier="Inès Morel.docx", etat_traitement="termine",
            texte_original="Cheffe de rayon, 8 personnes.",
            verdict=VerdictResult(verdict="non_retenu",
                                  motif_principal="Équipes encadrées de moins de 10 personnes"),
            statuts_criteres=[StatutCritereResultat(
                critere_id=crit.id, statut=StatutCritere.NON_REMPLI, source="calcule",
                explication="8 personnes encadrées")],
        )
        autre = Candidat(
            offre_id=offre.id, nom_fichier="Karim Benali.docx", etat_traitement="termine",
            texte_original="Directeur de site, 45 personnes.",
            verdict=VerdictResult(verdict="a_rencontrer", motif_principal="Tout est rempli"),
        )
        s.add(rejete)
        s.add(autre)
        s.commit()
        ids = (offre.id, rejete.id, autre.id)
    app = create_app()

    def _session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_llm_client] = lambda: llm
    return TestClient(app), engine, ids


def refus(http, cid):
    """Crée le brouillon de refus (Décision_Finale non enregistrée) et renvoie le message."""
    r = http.post(f"/api/candidats/{cid}/decision-finale", json={"type": "refuser"})
    assert r.status_code == 201, r.text
    return r.json()["message"]


def test_refus_brouillon_edition_puis_envoi_individuel():
    llm = ReplayLLMClient(structured=[{"texte": TEXTE_REFUS}])
    http, engine, (offre, cid, autre) = build(llm)
    msg = refus(http, cid)
    assert msg["statut"] == "brouillon" and msg["date_envoi"] is None
    assert "Karim" not in llm.calls[0][1][0] and "45 personnes" not in llm.calls[0][1][0]
    assert "moins de 10 personnes" in llm.calls[0][1][0]
    lst = http.get(f"/api/offres/{offre}/candidats").json()["candidats"]
    assert {c["id"]: c["decision_finale"] for c in lst}[str(cid)] is None  # pas encore décidé

    mid = msg["id"]
    r = http.put(f"/api/candidats/{cid}/messages/{mid}", json={"contenu": "Texte édité, relecture."})
    assert r.json()["contenu"] == "Texte édité, relecture."

    r = http.post(f"/api/candidats/{cid}/messages/{mid}/envoyer")
    assert r.json()["statut"] == "envoyé (simulé)" and r.json()["date_envoi"]
    assert http.put(f"/api/candidats/{cid}/messages/{mid}", json={"contenu": "x"}).status_code == 409
    lst = http.get(f"/api/offres/{offre}/candidats").json()["candidats"]
    assert {c["id"]: c["decision_finale"] for c in lst}[str(cid)] == "refuser"
    detail = http.get(f"/api/candidats/{cid}").json()
    assert detail["refus_en_attente"] is False
    assert [a["type"] for a in detail["actions"]] == ["decision_finale"] and detail["actions"][0]["date"]


def test_selection_entretien_genere_le_lien_sans_aucun_message():
    http, engine, (_, cid, _) = build(ReplayLLMClient())  # candidat « Non retenu » sélectionnable
    r = http.post(f"/api/candidats/{cid}/selection-entretien")
    assert r.status_code == 200 and r.json()["colonne"] == "entretien"
    with Session(engine) as s:
        token = s.get(Candidat, cid).token_entretien
        messages = s.exec(select(MessageCandidat)).all()
        # Seul un brouillon d'invitation (avec le lien), jamais envoyé ni décidé.
        assert [(m.type_decision, m.statut) for m in messages] == [("inviter", "brouillon")]
        assert token in messages[0].contenu
        assert s.get(Candidat, cid).decision_finale is None
    assert token and r.json()["chemin_lien"] == f"/entretien/{token}"


def test_alias_interne_selectionner_pour_entretien():
    http, engine, (_, cid, _) = build(ReplayLLMClient())
    with Session(engine) as s:
        c = sm.selectionner_pour_entretien(s, s.get(Candidat, cid))
        token = c.token_entretien
        assert token and c.selection_entretien_le is not None
        assert sm.selectionner_pour_entretien(s, c).token_entretien == token  # idempotent
        assert s.exec(select(MessageCandidat)).all() == []


@pytest.mark.parametrize(
    "methode, url, corps",
    [
        ("post", "/api/candidats/{cid}/actions", {"type": "refuser"}),
        ("post", "/api/candidats/{cid}/actions", {"type": "inviter"}),
        ("post", "/api/candidats/{cid}/actions", {"type": "attente"}),
        ("post", "/api/candidats/{cid}/invitation", None),
        ("post", "/api/offres/{offre}/refus-automatiques", None),
    ],
)
def test_anciennes_routes_retirees(methode, url, corps):
    http, engine, (offre, cid, _) = build(ReplayLLMClient())
    r = getattr(http, methode)(url.format(cid=cid, offre=offre), **({"json": corps} if corps else {}))
    assert r.status_code in (404, 405)
    with Session(engine) as s:
        assert s.exec(select(ActionRecruteur)).all() == []
        assert s.exec(select(MessageCandidat)).all() == []


def test_repli_gabarit_refus_fr_et_en():
    http, engine, (_, cid, _) = build(ReplayLLMClient(structured=[LLMUnavailableError("down")]))
    txt = refus(http, cid)["contenu"]
    assert "moins de 10 personnes" in txt and "relecture humaine" in txt
    assert "Karim" not in txt

    http, engine, (_, cid, _) = build(ReplayLLMClient(structured=[LLMUnavailableError("down")]))
    with Session(engine) as s:
        c = s.get(Candidat, cid)
        c.langue_entretien = "en"
        s.add(c)
        s.commit()
    txt = refus(http, cid)["contenu"]
    assert "human review" in txt and "Thank you" in txt


def test_llm_sans_relecture_est_complete():
    http, _, (_, cid, _) = build(ReplayLLMClient(structured=[{"texte": "Nous ne donnons pas suite."}]))
    assert "relecture humaine" in refus(http, cid)["contenu"]


def test_aucun_envoi_automatique_meme_si_l_ancienne_option_est_posee(monkeypatch):
    monkeypatch.setenv("AUTO_SEND_REFUS", "true")
    assert not hasattr(load_settings(), "auto_send_refus")
    http, engine, (_, cid, autre) = build(ReplayLLMClient(structured=[{"texte": TEXTE_REFUS}] * 2))
    m = refus(http, cid)
    assert m["statut"] == "brouillon" and m["date_envoi"] is None
    with Session(engine) as s:
        msgs = s.exec(select(MessageCandidat)).all()
        assert [x.statut for x in msgs] == ["brouillon"] and msgs[0].date_envoi is None
        assert s.get(Candidat, cid).decision_finale is None


def test_message_final_visible_sur_lien_candidat():
    # 3 réponses : questions personnalisées, questions tirées du CV (à l'ouverture de l'entretien),
    # puis le message de refus.
    http, engine, (_, cid, _) = build(ReplayLLMClient(structured=[{"texte": TEXTE_REFUS}] * 3))
    with Session(engine) as s:
        token = svc.generer_invitation(s, s.get(Candidat, cid)).token_entretien
    assert http.get(f"/api/entretien/{token}").json()["message_final"] is None
    m = refus(http, cid)
    http.post(f"/api/candidats/{cid}/messages/{m['id']}/envoyer")
    assert http.get(f"/api/entretien/{token}").json()["message_final"] == TEXTE_REFUS
