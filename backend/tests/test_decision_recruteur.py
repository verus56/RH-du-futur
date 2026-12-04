"""Décision du Recruteur exposée par les routes candidats.

L'objet historique ``decision`` (dernière action inviter/refuser/attente gagnante) reste lu pour
les lignes héritées, insérées ici directement en base : les routes qui les créaient sont retirées
(tâche 20.4). Le flux courant (``decision-finale`` + ``envoyer``) est vérifié en dernier.
"""

from datetime import datetime, timedelta, timezone

from sqlmodel import Session, select

from app.models.tables import ActionRecruteur, MessageCandidat
from tests.test_decisions import build, refus

TEXTE = "Bonjour, nous ne pouvons donner suite. Une relecture humaine est possible sur demande."
T0 = datetime(2026, 1, 10, 9, 0, tzinfo=timezone.utc)


def _llm():
    from app.services.llm_client import LLMUnavailableError, ReplayLLMClient

    return ReplayLLMClient(structured=[{"texte": TEXTE}, LLMUnavailableError("down")] * 4)


def _legacy(engine, cid, type_, minutes, message=None):
    """Insère une action héritée (et son message : 'en_attente' ou 'envoyé (simulé)')."""
    with Session(engine) as s:
        s.add(ActionRecruteur(candidat_id=cid, type=type_, date=T0 + timedelta(minutes=minutes)))
        if message:
            s.add(MessageCandidat(
                candidat_id=cid, contenu="m", statut=message,
                date_envoi=T0 + timedelta(minutes=minutes, seconds=30) if message.startswith("envoy") else None,
            ))
        s.commit()


def _cand(http, offre, cid):
    lst = http.get(f"/api/offres/{offre}/candidats").json()
    return next(c for c in lst["candidats"] if c["id"] == str(cid)), lst["compteurs"]


def test_sans_action_aucune_decision_et_compteurs():
    http, _, (offre, cid, autre) = build(_llm())
    c, compteurs = _cand(http, offre, cid)
    assert c["decision"] == {"type": None, "date": None, "message_statut": None, "date_message": None}
    assert compteurs["a_decider"] == 2
    assert compteurs["invites"] == compteurs["refuses"] == compteurs["en_attente"] == 0
    assert compteurs["non_retenu"] == 1 and compteurs["a_rencontrer"] == 1  # totaux par verdict


def test_refus_herite_brouillon_puis_envoye():
    http, engine, (offre, cid, _) = build(_llm())
    _legacy(engine, cid, "refuser", 0, message="en_attente")
    c, compteurs = _cand(http, offre, cid)
    assert c["decision"]["type"] == "refuser" and c["decision"]["date"]
    assert c["decision"]["message_statut"] == "en_attente"
    assert compteurs["refuses"] == 1 and compteurs["a_decider"] == 1
    with Session(engine) as s:
        mid = s.exec(select(MessageCandidat)).one().id
    http.post(f"/api/candidats/{cid}/messages/{mid}/envoyer")
    c, _ = _cand(http, offre, cid)
    assert c["decision"]["message_statut"] == "envoyé (simulé)" and c["decision"]["date_message"]
    assert http.get(f"/api/candidats/{cid}").json()["decision"]["type"] == "refuser"


def test_la_derniere_action_heritee_gagne():
    http, engine, (offre, cid, _) = build(_llm())
    _legacy(engine, cid, "refuser", 0)
    _legacy(engine, cid, "inviter", 1, message="en_attente")
    c, compteurs = _cand(http, offre, cid)
    assert c["decision"]["type"] == "inviter" and c["decision"]["message_statut"] == "en_attente"
    assert (compteurs["invites"], compteurs["refuses"]) == (1, 0)
    _legacy(engine, cid, "refuser", 2)
    c, compteurs = _cand(http, offre, cid)
    assert c["decision"]["type"] == "refuser"
    assert (compteurs["invites"], compteurs["refuses"]) == (0, 1)


def test_attente_heritee_reste_dans_sa_voie_sans_message():
    http, engine, (offre, cid, _) = build(_llm())
    _legacy(engine, cid, "refuser", 0)
    _legacy(engine, cid, "attente", 1)
    c, compteurs = _cand(http, offre, cid)
    assert c["decision"]["type"] == "attente" and c["decision"]["message_statut"] is None
    assert compteurs["en_attente"] == 1 and compteurs["refuses"] == 0
    assert compteurs["a_decider"] == 1  # l'autre candidat seulement


def test_filtre_decision():
    http, engine, (offre, cid, autre) = build(_llm())
    _legacy(engine, cid, "refuser", 0)

    def ids(q):
        r = http.get(f"/api/offres/{offre}/candidats?decision={q}").json()
        return {c["id"] for c in r["candidats"]}, r["total"]

    assert ids("refuser") == ({str(cid)}, 1)
    assert ids("aucune") == ({str(autre)}, 1)
    assert ids("inviter") == (set(), 0)
    assert http.get(f"/api/offres/{offre}/candidats?decision=x").status_code == 422


def test_flux_courant_decision_finale_enregistree_seulement_apres_envoi():
    http, _, (offre, cid, _) = build(_llm())
    msg = refus(http, cid)
    c, _ = _cand(http, offre, cid)
    assert c["decision_finale"] is None and c["decision"]["type"] is None  # brouillon : rien d'enregistré
    http.post(f"/api/candidats/{cid}/messages/{msg['id']}/envoyer")
    c, _ = _cand(http, offre, cid)
    assert c["decision_finale"] == "refuser"
    assert c["decision_finale_message_statut"] == "envoyé (simulé)"
