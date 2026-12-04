"""Property 29 : le Message_Candidat ne divulgue ni score, ni recommandation, ni Verdict.

Feature: rh-du-futur-recrutement, Property 29: Le Message_Candidat ne divulgue ni score, ni recommandation, ni Verdict

**Validates: Requirements 25.3, 25.4, 25.11, 12.4**

LLM rejoué (aucun réseau), bases SQLite en mémoire (jamais backend/data).
"""

import asyncio
import re
import unicodedata

from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.db import get_session
from app.main import create_app
from app.models.enums import CodeCritere, NiveauCritere, StatutCritere
from app.models.schemas import StatutCritereResultat, VerdictResult
from app.models.tables import Candidat, Critere, Offre
from app.services import service_messaging as sm
from app.services.llm_client import ReplayLLMClient, get_llm_client

# --------------------------------------------------------------------------- oracle (côté test)
_ORACLE = re.compile(
    r"verdict|score|scoring|recommand|recommend|a rencontrer|a examiner|non retenu|"
    r"niveau de confiance|confidence level|\d+\s*/\s*100|\d+\s*%"
)
_CHAMP = re.compile(r"\[[^\]\n]+\]|\{[^}\n]+\}|<[^>\n]+>")


def _plat(t: str) -> str:
    n = unicodedata.normalize("NFKD", t)
    return "".join(ch for ch in n if not unicodedata.combining(ch)).lower()


def oracle_divulgue(t: str) -> bool:
    return _ORACLE.search(_plat(t)) is not None


# --------------------------------------------------------------------------- générateurs
FUITES = [
    "Votre score est de 85/100.", "Score: 72", "Your score is 91 %.", "Nous vous recommandons.",
    "Recommendation: to meet", "Verdict : non retenu", "Votre profil est à rencontrer.",
    "Statut : à examiner", "Niveau de confiance 80%", "Confidence level: high", "Noté 64 / 100.",
    "VERDICT final", "Évaluation: Recommandé", "Scoring interne",
]
MOTS_MOTIF = ["score", "verdict", "non retenu", "à rencontrer", "85/100", "70 %", "recommandé",
              "management", "équipes de moins de 10 personnes", "anglais", "expérience", "Python"]
NOMS_AUTRES = ["Karim", "Benali", "Zoé", "Dupont"]
PLACEHOLDERS = ["[Prénom]", "{nom}", "<candidat>", "[Nom du candidat]"]
BENINS = {
    "fr": "Bonjour,\n\nMerci pour votre candidature. Cordialement,\nL'équipe recrutement",
    "en": "Hello,\n\nThank you for your application. Best regards,\nThe recruitment team",
}


@st.composite
def brouillons(draw, langue):
    kind = draw(st.sampled_from(["fuite", "noms", "champs", "benin", "vide", "panne", "long"]))
    base = BENINS[langue]
    if kind == "fuite":
        return base + "\n" + " ".join(draw(st.lists(st.sampled_from(FUITES), min_size=1, max_size=3)))
    if kind == "noms":
        return base + f"\nContrairement à {draw(st.sampled_from(NOMS_AUTRES))}, vous..."
    if kind == "champs":
        return draw(st.sampled_from(PLACEHOLDERS)) + " " + base
    if kind == "vide":
        return "   "
    if kind == "panne":
        return None  # le LLM lève une erreur
    if kind == "long":
        return base + "x" * (sm.MAX_CHARS + 1)
    return base


def _etat_candidat(offre_id, crit_id, verdict, motif, expl, langue, nom):
    return Candidat(
        offre_id=offre_id, nom_fichier=nom, etat_traitement="termine",
        texte_original="Cheffe de rayon.", langue_entretien=langue,
        verdict=VerdictResult(verdict=verdict, motif_principal=motif),
        statuts_criteres=[StatutCritereResultat(
            critere_id=crit_id, statut=StatutCritere.NON_REMPLI, source="calcule", explication=expl)],
    )


def _monde(verdict, motif, expl, langue):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    s = Session(engine)
    offre = Offre(texte_annonce="x", criteres_valides=True)
    s.add(offre)
    crit = Critere(offre_id=offre.id, libelle="Management", niveau=NiveauCritere.ELIMINATOIRE,
                   code=CodeCritere.MANAGEMENT)
    s.add(crit)
    c = _etat_candidat(offre.id, crit.id, verdict, motif, expl, langue, "Inès Morel.docx")
    autre = _etat_candidat(offre.id, crit.id, "a_rencontrer", "Tout est rempli", "ok", "fr",
                           "Karim Benali.docx")
    autre2 = _etat_candidat(offre.id, crit.id, "a_examiner", "Partiel", "ok", "fr",
                            "Zoé Dupont.docx")
    for x in (c, autre, autre2):
        s.add(x)
    s.commit()
    s.refresh(c)
    return engine, s, c


texte_motif = st.lists(st.sampled_from(MOTS_MOTIF), min_size=1, max_size=4).map(" ".join)


@settings(max_examples=120, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    data=st.data(),
    type_=st.sampled_from(["accepter", "refuser"]),
    langue=st.sampled_from(["fr", "en"]),
    verdict=st.sampled_from(["a_rencontrer", "a_examiner", "non_retenu"]),
    motif=texte_motif,
    expl=texte_motif,
)
def test_property_29_message_sans_divulgation(data, type_, langue, verdict, motif, expl):
    """Feature: rh-du-futur-recrutement, Property 29: Le Message_Candidat ne divulgue ni score, ni recommandation, ni Verdict"""
    brouillon = data.draw(brouillons(langue))
    engine, s, c = _monde(verdict, motif, expl, langue)
    try:
        llm = ReplayLLMClient(structured=[
            RuntimeError("panne") if brouillon is None else {"texte": brouillon}])
        msg = asyncio.run(sm.generer_brouillon_decision(s, c, type_, llm))
        t = msg.contenu
        assert t.strip()
        assert not oracle_divulgue(t), t
        assert sm.message_decision_valide(t)
        assert not _CHAMP.search(t), t
        mots = set(re.split(r"[^a-z]+", _plat(t)))
        assert not mots & {"karim", "benali", "dupont", "zoe"}, t
        assert ("Bonjour" in t) if langue == "fr" else ("Hello" in t), t
        if type_ == "refuser":
            assert re.search(r"relecture humaine|human review", t, re.IGNORECASE), t
        assert msg.statut == "brouillon" and msg.type_decision == type_
    finally:
        s.close()
        engine.dispose()


@settings(max_examples=150, deadline=None)
@given(st.lists(st.sampled_from(FUITES + MOTS_MOTIF + list(BENINS.values()) + ["Café 5 %", "12/20"]),
                max_size=5).map(" ".join) | st.text(max_size=60))
def test_validation_concorde_avec_l_oracle(texte):
    """Feature: rh-du-futur-recrutement, Property 29: Le Message_Candidat ne divulgue ni score, ni recommandation, ni Verdict"""
    assert sm.message_decision_valide(texte) == (not oracle_divulgue(texte))


# --------------------------------------------------------------------------- route d'envoi
def _client(llm):
    engine, s, c = _monde("non_retenu", "Équipes de moins de 10 personnes", "8 personnes", "fr")
    app = create_app()

    def _session():
        with Session(engine) as x:
            yield x

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_llm_client] = lambda: llm
    return TestClient(app), c.id


def test_envoi_revalide_le_texte_edite():
    """Un brouillon édité avec un score, un autre candidat ou un champ vide est refusé (422)."""
    http, cid = _client(ReplayLLMClient(structured=[{"texte": BENINS["fr"] + " relecture humaine"}]))
    r = http.post(f"/api/candidats/{cid}/decision-finale", json={"type": "refuser"})
    assert r.status_code == 201, r.text
    mid = r.json()["message"]["id"]
    for mauvais in ("Votre score est de 85/100.", "Verdict : non retenu", "Bonjour [Prénom]",
                    "Contrairement à Karim, non."):
        http.put(f"/api/candidats/{cid}/messages/{mid}", json={"contenu": mauvais})  # édition libre
        r = http.post(f"/api/candidats/{cid}/messages/{mid}/envoyer")
        assert r.status_code == 422 and "ne peut pas être envoyé" in r.json()["detail"]
        assert http.get(f"/api/candidats/{cid}").json()["actions"] == []  # aucune décision
    http.put(f"/api/candidats/{cid}/messages/{mid}",
             json={"contenu": "Bonjour, nous ne donnons pas suite. Relecture humaine possible."})
    r = http.post(f"/api/candidats/{cid}/messages/{mid}/envoyer")
    assert r.status_code == 200 and r.json()["statut"] == "envoyé (simulé)"
