"""Mail d'invitation au pré-entretien : brouillon à la sélection, relecture, envoi simulé (sans décision)."""

from uuid import UUID

from sqlmodel import Session, select

from app.models.tables import Candidat, MessageCandidat
from app.services.llm_client import ReplayLLMClient
from tests.test_decisions import build


def _selection(http, cid):
    r = http.post(f"/api/candidats/{cid}/selection-entretien")
    assert r.status_code == 200, r.text
    return r.json()


def test_selection_cree_un_brouillon_d_invitation_avec_le_lien():
    http, engine, (_, cid, _) = build(ReplayLLMClient())
    sortie = _selection(http, cid)
    brouillon = sortie["message"]
    assert brouillon["type_decision"] == "inviter" and brouillon["statut"] == "brouillon"
    assert sortie["chemin_lien"] in brouillon["contenu"]


def test_envoi_du_mail_d_invitation_simule_sans_decision():
    http, engine, (_, cid, _) = build(ReplayLLMClient())
    brouillon = _selection(http, cid)["message"]
    r = http.post(f"/api/candidats/{cid}/messages/{brouillon['id']}/envoyer")
    assert r.status_code == 200, r.text
    assert r.json()["statut"] == "envoyé (simulé)"
    with Session(engine) as s:
        assert s.get(Candidat, cid).decision_finale is None
        assert s.get(Candidat, cid).decision_finale_message_id is None
    detail = http.get(f"/api/candidats/{cid}").json()
    assert detail["decision"]["type"] is None  # l'invitation ne compte pas comme décision
    assert detail["refus_en_attente"] is False


def test_mail_d_invitation_modifie_avec_un_score_refuse_a_l_envoi():
    http, engine, (_, cid, _) = build(ReplayLLMClient())
    brouillon = _selection(http, cid)["message"]
    r = http.put(f"/api/candidats/{cid}/messages/{brouillon['id']}",
                 json={"contenu": "Bonjour, votre score est de 92/100."})
    assert r.status_code == 200
    r = http.post(f"/api/candidats/{cid}/messages/{brouillon['id']}/envoyer")
    assert r.status_code == 422
    with Session(engine) as s:
        assert s.get(MessageCandidat, UUID(brouillon["id"])).statut == "brouillon"


def test_reselection_remplace_le_brouillon_d_invitation():
    http, engine, (_, cid, _) = build(ReplayLLMClient())
    _selection(http, cid)
    with Session(engine) as s:
        assert len(s.exec(select(MessageCandidat)).all()) == 1
