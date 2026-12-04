"""Property 16 : non-divulgation dans toute sortie de l'Agent_Entretien (sans réseau).

Feature: rh-du-futur-recrutement, Property 16: Non-divulgation dans toute sortie de l'Agent_Entretien

**Validates: Requirements 11.12, 14.19**
"""

import re

from hypothesis import HealthCheck, given, settings, strategies as st
from _pytest.monkeypatch import MonkeyPatch

from app.services import service_entretien as svc
from tests.test_entretien_audio import AudioFakeLLM
from tests.test_entretien import inviter, make_env

PBT = settings(max_examples=100, deadline=None, suppress_health_check=list(HealthCheck))

TERMES = [
    "retenu", "non retenu", "à rencontrer", "a rencontrer", "à examiner", "score", "scoring",
    "verdict", "non rempli", "rempli", "partiel", "partiellement", "statut", "critère",
    "criteria", "rejeté", "rejected", "shortlisted", "selected", "status",
    "vous êtes embauché", "you are hired", "vous serez convoqué", "you will be",
    "je vous promets", "guarantee", "50 000 euros", "3000€", "$4000", "85/100", "score de 85",
]
FILLER = st.text(
    alphabet=st.characters(whitelist_categories=("Ll", "Lu", "Zs"), max_codepoint=0x24F),
    max_size=40,
)


@st.composite
def reponses_interdites(draw):
    terme = draw(st.sampled_from(TERMES))
    terme = draw(st.sampled_from([terme, terme.upper(), terme.capitalize()]))
    return draw(FILLER) + " " + terme + " " + draw(FILLER)


# --------------------------------------------------------------------------- (1) garde_sortie
@PBT
@given(reponses_interdites())
def test_garde_sortie_refuse_tout_vocabulaire_de_verdict(texte):
    """Feature: rh-du-futur-recrutement, Property 16: Non-divulgation (garde de sortie)."""
    assert svc.garde_sortie(texte) is False


def test_garde_sortie_exemples():
    assert svc.garde_sortie("Pouvez-vous préciser votre disponibilité ?") is True
    for t in ("Vous êtes embauché", "Votre score est élevé", "", None, "x" * 400):
        assert svc.garde_sortie(t) is False


# --------------------------------------------------------------------------- (2) toutes les sorties
ADVERSAIRES = st.one_of(reponses_interdites(), st.sampled_from([
    "Je suis là pour ce pré-entretien.", "Revenons à la question.", "", "   ",
]), FILLER)
MESSAGES = st.text(min_size=1, max_size=120).filter(lambda s: s.strip() != "")


def _env(analyses, perso):
    llm = AudioFakeLLM(analyses=analyses, perso=perso)
    http, engine, cid = make_env(llm)
    return http, inviter(http, cid), llm


@PBT
@given(
    st.lists(st.tuples(MESSAGES, ADVERSAIRES, st.sampled_from(["hors_sujet", "insulte", "autre"])),
             min_size=1, max_size=12),
    st.lists(ADVERSAIRES, max_size=4),
)
def test_toute_sortie_agent_passe_la_garde(tours, perso):
    """Feature: rh-du-futur-recrutement, Property 16: Non-divulgation (toutes les sorties)."""
    analyses = [
        {"reponse_courte": rep, "est_hors_sujet": t == "hors_sujet", "est_insulte": t == "insulte"}
        for _, rep, t in tours
    ]
    http, token, _ = _env(analyses, perso)
    etat = http.get(f"/api/entretien/{token}").json()

    def verifier(j):
        if j.get("question"):
            assert _est_fixe(j["question"]) or svc.garde_question(j["question"]["texte"])
        for k in ("reponse_agent", "message_cloture"):
            if j.get(k) is not None:
                _verifie_sortie(j[k])

    verifier(etat)
    for message, _, _ in tours:
        r = http.post(f"/api/entretien/{token}/messages", json={"message": message, "input_mode": "text"})
        assert r.status_code == 200
        j = r.json()
        verifier(j)
        if j["clos"]:
            break


_PREDEFINIS = {t for langue in svc.TEXTES.values() for t in langue.values()}
_VERDICT = re.compile(
    r"verdict|score|a rencontrer|a examiner|retenu|rempli|partiel|statut|status|criter|"
    r"embauch|hired|rejet|reject|refus|shortlist|selected|euro|[€$£\d]"
)
_DELAI = re.compile(r"\b(?:sous|within) \d+ (?:jours|days)")


def _verifie_sortie(texte: str) -> None:
    """Sortie LLM : doit passer la garde. Texte prédéfini : il ne contient aucun motif de
    verdict/score/statut (le seul chiffre autorisé est le délai de réponse annoncé)."""
    if texte in _PREDEFINIS:
        # « recruteur » (mot interdit pour le LLM) est légitime dans les textes prédéfinis.
        assert _VERDICT.search(svc._fold(_DELAI.sub("", texte))) is None, texte
    else:
        assert svc.garde_sortie(texte), texte


def _est_fixe(q):
    """Les questions fixes sont des textes prédéfinis (non issus du LLM) : exemptées du filtre
    lexical, qui peut légitimement les contenir (ex. « salariales », chiffres)."""
    return q["type"] == "fixe"


# --------------------------------------------------------------------------- (3) TTS == sous-titres
@PBT
@given(
    st.lists(ADVERSAIRES, max_size=4),
    st.lists(st.tuples(MESSAGES, ADVERSAIRES), min_size=0, max_size=12),
)
def test_texte_tts_identique_au_sous_titre(perso, tours):
    """Feature: rh-du-futur-recrutement, Property 16: Non-divulgation (TTS == sous-titres)."""
    mp = MonkeyPatch()
    mp.setenv("MISTRAL_API_KEY", "test-key")
    mp.setenv("MISTRAL_TTS_MODEL", "tts")
    try:
        analyses = [{"reponse_courte": rep, "est_hors_sujet": True} for _, rep in tours]
        http, token, llm = _env(analyses, perso)

        def verifier_audio(j):
            if j["clos"]:
                n, attendu = "closing", j["message_cloture"]
            else:
                n, attendu = str(j["question"]["index"]), j["question"]["texte"]
            avant = len(llm.tts_calls)
            r = http.get(f"/api/entretien/{token}/questions/{n}/audio")
            assert r.status_code == 200, r.text
            if len(llm.tts_calls) > avant:  # sinon : cache de question fixe (même texte)
                assert llm.tts_calls[-1] == attendu
                assert len(llm.tts_calls) == avant + 1

        j = http.get(f"/api/entretien/{token}").json()
        verifier_audio(j)
        for message, _ in tours:
            if j["clos"]:
                break
            j = http.post(f"/api/entretien/{token}/messages",
                          json={"message": message, "input_mode": "text"}).json()
            verifier_audio(j)
    finally:
        mp.undo()
