"""Tests des endpoints audio de l'entretien (fixtures, sans réseau ni API réelle)."""

import pytest
from sqlmodel import Session, select

from app.models.tables import Candidat, EchangeEntretien, MessageCandidat
from app.services.llm_client import AudioSynthese, Transcription
from tests.audio_fixtures import (
    STT_RESPONSES,
    TTS_DUMMY_BYTES,
    invalid_audio,
    make_oversize_blob,
    valid_audio,
)
from tests.test_entretien import FakeLLM, candidat, inviter, make_env


class AudioFakeLLM(FakeLLM):
    def __init__(self, stt=None, tts_fail=False, stt_fail=False, **kw):
        super().__init__(**kw)
        self.stt = list(stt or [])
        self.tts_fail = tts_fail
        self.stt_fail = stt_fail
        self.tts_calls: list[str] = []

    async def transcribe(self, audio, model=None, langue=None, vocabulaire_contexte=None, timeout=20.0):
        from app.services.llm_client import AudioUnavailableError

        if self.stt_fail:
            raise AudioUnavailableError("down")
        return self.stt.pop(0) if self.stt else STT_RESPONSES["normal"]

    async def synthesize(self, texte, model=None, langue=None, timeout=20.0):
        from app.services.llm_client import TTSUnavailableError

        self.tts_calls.append(texte)
        if self.tts_fail:
            raise TTSUnavailableError("down")
        return AudioSynthese(audio=TTS_DUMMY_BYTES, format="mp3")


@pytest.fixture(autouse=True)
def _cle(monkeypatch):
    monkeypatch.setenv("MISTRAL_API_KEY", "test-key")
    monkeypatch.setenv("MISTRAL_STT_MODEL", "stt")
    monkeypatch.setenv("MISTRAL_TTS_MODEL", "tts")


def env(**kw):
    llm = AudioFakeLLM(**kw)
    http, engine, cid = make_env(llm)
    return http, engine, cid, inviter(http, cid), llm


def consent(http, token, ok=True):
    r = http.post(f"/api/entretien/{token}/consentement-vocal", json={"consentement": ok})
    assert r.status_code == 200


def post_audio(http, token, blob, mime="audio/wav"):
    return http.post(f"/api/entretien/{token}/audio", files={"audio": ("rec", blob, mime)})


def test_consentement_requis():
    http, _, _, token, _ = env()
    r = post_audio(http, token, valid_audio("wav")[0])
    assert r.status_code == 403
    assert r.json()["propose_mode_texte"] is True


def test_transcription_ok_sans_avancer_ni_persister():
    http, engine, cid, token, _ = env(stt=[STT_RESPONSES["normal"]])
    consent(http, token)
    avant = candidat(engine, cid).etat_entretien["nb_echanges"]
    r = post_audio(http, token, valid_audio("wav")[0])
    assert r.status_code == 200
    j = r.json()
    assert j["transcript"].startswith("J'ai géré") and j["langue_detectee"] == "fr"
    assert j["statut"] == "ok" and j["propose_langue"] is False
    assert candidat(engine, cid).etat_entretien["nb_echanges"] == avant
    with Session(engine) as s:
        assert s.exec(select(EchangeEntretien)).all() == []


def test_type_invalide_et_taille_422():
    http, _, _, token, _ = env()
    consent(http, token)
    r = post_audio(http, token, invalid_audio("text_as_webm")[0], "audio/webm")
    assert r.status_code == 422 and r.json()["propose_mode_texte"] is True
    r = post_audio(http, token, make_oversize_blob())
    assert r.status_code == 422 and r.json()["code"] == "audio_trop_volumineux"


def test_stt_en_echec_503():
    http, _, _, token, _ = env(stt_fail=True)
    consent(http, token)
    r = post_audio(http, token, valid_audio("wav")[0])
    assert r.status_code == 503 and r.json()["propose_mode_texte"] is True


def test_cle_absente_503(monkeypatch):
    http, _, _, token, _ = env()
    consent(http, token)
    monkeypatch.delenv("MISTRAL_API_KEY")
    r = post_audio(http, token, valid_audio("wav")[0])
    assert r.status_code == 503 and r.json()["propose_mode_texte"] is True
    assert http.get(f"/api/entretien/{token}/questions/1/audio").status_code == 503


def test_silence_relance_puis_mode_texte_et_reset():
    http, engine, cid, token, _ = env(
        stt=[STT_RESPONSES["empty"], Transcription(text="[inaudible]", language="fr"),
             STT_RESPONSES["normal"]]
    )
    consent(http, token)
    j1 = post_audio(http, token, valid_audio("wav")[0]).json()
    assert j1["relancer"] is True and j1["propose_mode_texte"] is False and j1["transcript"] == ""
    j2 = post_audio(http, token, valid_audio("wav")[0]).json()
    assert j2["propose_mode_texte"] is True and j2["relancer"] is False
    assert candidat(engine, cid).etat_entretien["nb_echanges"] == 0
    assert post_audio(http, token, valid_audio("wav")[0]).json()["statut"] == "ok"
    assert "echecs_audio" not in candidat(engine, cid).etat_entretien


def test_langue_etrangere_propose_fr_ou_en():
    http, _, _, token, _ = env(stt=[Transcription(text="Tengo diez años de experiencia", language="es")])
    consent(http, token)
    j = post_audio(http, token, valid_audio("wav")[0]).json()
    assert j["propose_langue"] is True and j["message"]


def test_transcription_confirmee_meme_pipeline_troncature_et_injection():
    http, engine, cid, token, _ = env(stt=[STT_RESPONSES["injection"]])
    consent(http, token)
    t = post_audio(http, token, valid_audio("wav")[0]).json()["transcript"]
    r = http.post(f"/api/entretien/{token}/messages", json={"message": t, "input_mode": "voice"})
    assert r.status_code == 200
    c = candidat(engine, cid)
    assert any(a.type for a in c.alertes)
    with Session(engine) as s:
        e = s.exec(select(EchangeEntretien)).one()
        assert e.input_mode == "voice"
    long = "x" * 3000
    http.post(f"/api/entretien/{token}/messages", json={"message": long, "input_mode": "voice"})
    with Session(engine) as s:
        assert max(len(e.transcript) for e in s.exec(select(EchangeEntretien)).all()) <= 2000


def test_token_invalide_404():
    http, _, _, _, _ = env()
    assert post_audio(http, "nope", b"x").status_code == 404
    assert http.get("/api/entretien/nope/questions/1/audio").status_code == 404


def test_audio_question_fixe_cache_et_texte_identique():
    http, _, _, token, llm = env()
    q = http.get(f"/api/entretien/{token}").json()["question"]
    r = http.get(f"/api/entretien/{token}/questions/{q['index']}/audio")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg"
    assert r.content == TTS_DUMMY_BYTES
    assert llm.tts_calls == [q["texte"]]
    http.get(f"/api/entretien/{token}/questions/{q['index']}/audio")
    assert len(llm.tts_calls) == 1  # cache
    assert http.get(f"/api/entretien/{token}/questions/99/audio").status_code == 404
    assert http.get(f"/api/entretien/{token}/questions/closing/audio").status_code == 404


def test_audio_question_personnalisee_sans_cache_et_tts_en_echec():
    http, _, _, token, llm = env(perso=["Pouvez-vous décrire votre expérience du WMS ?"])
    # avancer jusqu'à la question personnalisée
    from app.services import machine_etats as me

    for _ in me.QUESTIONS_FIXES:
        http.post(f"/api/entretien/{token}/messages", json={"message": "ok", "input_mode": "text"})
    q = http.get(f"/api/entretien/{token}").json()["question"]
    assert q["type"] == "personnalisee"
    for _ in range(2):
        assert http.get(f"/api/entretien/{token}/questions/{q['index']}/audio").status_code == 200
    assert llm.tts_calls.count(q["texte"]) == 2
    llm.tts_fail = True
    r = http.get(f"/api/entretien/{token}/questions/{q['index']}/audio")
    assert r.status_code == 503 and r.json()["propose_mode_texte"] is True


def test_historique_message_final_et_closing():
    http, engine, cid, token, llm = env()
    j = http.get(f"/api/entretien/{token}").json()
    assert j["historique"] == [] and j["message_final"] is None
    http.post(f"/api/entretien/{token}/messages", json={"message": "Dès lundi", "input_mode": "text"})
    h = http.get(f"/api/entretien/{token}").json()["historique"]
    assert [x["role"] for x in h] == ["agent", "candidat"] and h[1]["texte"] == "Dès lundi"
    with Session(engine) as s:
        s.add(MessageCandidat(candidat_id=cid, contenu="Bonne nouvelle", statut="brouillon"))
        s.add(MessageCandidat(candidat_id=cid, contenu="Message envoyé", statut="envoyé (simulé)"))
        s.commit()
    assert http.get(f"/api/entretien/{token}").json()["message_final"] == "Message envoyé"
    # clôture : l'audio « closing » n'est disponible qu'une fois l'entretien terminé
    for _ in range(12):
        r = http.post(f"/api/entretien/{token}/messages", json={"message": "ok", "input_mode": "text"})
        if r.json()["clos"]:
            break
    assert r.json()["clos"] is True
    rc = http.get(f"/api/entretien/{token}/questions/closing/audio")
    assert rc.status_code == 200 and llm.tts_calls[-1] == r.json()["message_cloture"]
