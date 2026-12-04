"""Tests complémentaires du flux vocal (tâche 10.5) : fixtures uniquement, aucune API réelle.

Complète test_audio_service / test_entretien_audio / test_tts_service : durée > 60 s,
formats ffmpeg réels, suppression des fichiers temporaires côté route, timeout STT côté route,
troncature à 2 000 caractères, TTS en échec => texte seul, mode vocal sans clé API.
"""
import asyncio
import io
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

import pytest
from sqlmodel import Session, select

import app.services.audio_service as mod
from app.models.tables import EchangeEntretien
from app.services.audio_service import (
    AudioService, AudioTooLargeError, detecter_type, duree_wav_secondes,
)
from app.services.llm_client import ReplayLLMClient, Transcription
from tests.audio_fixtures import STT_RESPONSES, valid_audio
from tests.test_entretien_audio import _cle, consent, env, post_audio  # noqa: F401 (_cle autouse)


def wav_silence(secondes: float, rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(rate * secondes))
    return buf.getvalue()


def tmp_entries():
    return {p.name for p in Path(tempfile.gettempdir()).glob("audio_*")}


# ----------------------------------------------------------------- durée (14.x, 11.13)
def test_duree_wav_lue_depuis_entete():
    assert abs(duree_wav_secondes(wav_silence(2.0)) - 2.0) < 0.01
    assert duree_wav_secondes(b"pas un wav") is None


def test_service_rejette_plus_de_65_s_et_accepte_60_s():
    svc = AudioService(ReplayLLMClient(transcriptions=[Transcription("bonjour tout le monde", "fr")]))
    with pytest.raises(AudioTooLargeError):
        asyncio.run(svc.transcrire(wav_silence(70)))
    r = asyncio.run(svc.transcrire(wav_silence(60)))
    assert r.status == "ok"


def test_route_audio_trop_long_422_mode_texte():
    http, _, _, token, _ = env()
    consent(http, token)
    r = post_audio(http, token, wav_silence(70))
    assert r.status_code == 422 and r.json()["propose_mode_texte"] is True


# ----------------------------------------------------------------- ffmpeg réel, plusieurs formats
@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg absent")
# Formats acceptés tels quels (FORMATS_DIRECTS : wav, mpeg, ogg) ; les autres sont convertis en WAV.
@pytest.mark.parametrize("codec,fmt,ext,attendu", [
    ("libopus", "webm", "webm", "wav"), ("aac", "mp4", "mp4", "wav"), ("libvorbis", "ogg", "ogg", "ogg"),
])
def test_normalisation_ffmpeg_formats(tmp_path, codec, fmt, ext, attendu):
    out = tmp_path / f"a.{ext}"
    res = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=0.3", "-c:a", codec,
                          "-f", fmt, str(out)], capture_output=True)
    if res.returncode != 0:
        pytest.skip(f"codec {codec} indisponible")
    blob = out.read_bytes()
    avant = tmp_entries()
    sortie = asyncio.run(AudioService(ReplayLLMClient()).normaliser(blob))
    assert detecter_type(sortie) == attendu and tmp_entries() == avant
    if attendu == "wav":
        assert duree_wav_secondes(sortie) is not None and duree_wav_secondes(sortie) < 5


# ----------------------------------------------------------------- suppression de l'audio (route)
def test_aucun_fichier_temporaire_apres_succes_et_echec():
    avant = tmp_entries()
    http, _, _, token, llm = env(stt=[STT_RESPONSES["normal"]])
    consent(http, token)
    webm = valid_audio("webm")[0]
    post_audio(http, token, webm, "audio/webm")
    assert tmp_entries() == avant
    llm.stt_fail = True
    r = post_audio(http, token, webm, "audio/webm")
    assert r.status_code in (422, 503) and tmp_entries() == avant


def test_route_timeout_stt_503(monkeypatch):
    monkeypatch.setattr(mod, "TRANSCRIPTION_TIMEOUT_S", 0.05)
    http, _, _, token, llm = env()
    consent(http, token)

    async def lent(*a, **k):
        await asyncio.sleep(2)
    llm.transcribe = lent
    r = post_audio(http, token, valid_audio("wav")[0])
    assert r.status_code == 503 and r.json()["propose_mode_texte"] is True


# ----------------------------------------------------------------- transcription longue / injection
def test_transcription_longue_tronquee_a_2000_et_persistee_sans_audio():
    http, engine, _, token, _ = env(stt=[STT_RESPONSES["long"]])
    consent(http, token)
    t = post_audio(http, token, valid_audio("wav")[0]).json()["transcript"]
    assert len(t) > 2000
    r = http.post(f"/api/entretien/{token}/messages", json={"message": t, "input_mode": "voice"})
    assert r.status_code == 200
    with Session(engine) as s:
        e = s.exec(select(EchangeEntretien)).one()
        assert 0 < len(e.transcript) <= 2000


# ----------------------------------------------------------------- TTS / clé API
def test_tts_en_echec_question_fixe_texte_seul():
    http, _, _, token, llm = env()
    llm.tts_fail = True
    q = http.get(f"/api/entretien/{token}").json()["question"]
    assert q["texte"]
    r = http.get(f"/api/entretien/{token}/questions/{q['index']}/audio")
    assert r.status_code == 503 and r.json()["propose_mode_texte"] is True
    # l'entretien continue en texte
    assert http.post(f"/api/entretien/{token}/messages", json={"message": "ok", "input_mode": "text"}).status_code == 200


def test_cache_tts_questions_fixes_par_langue(monkeypatch):
    http, _, _, token, llm = env()
    q = http.get(f"/api/entretien/{token}").json()["question"]
    for _ in range(3):
        assert http.get(f"/api/entretien/{token}/questions/{q['index']}/audio").status_code == 200
    assert len(llm.tts_calls) == 1


def test_mode_vocal_indisponible_sans_cle(monkeypatch):
    http, _, _, token, _ = env()
    consent(http, token)
    monkeypatch.delenv("MISTRAL_API_KEY")
    r = post_audio(http, token, valid_audio("wav")[0])
    assert r.status_code == 503 and r.json()["code"] == "llm_api_key_missing"
