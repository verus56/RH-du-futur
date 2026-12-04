import asyncio
import logging
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from app.services.audio_service import (
    MAX_AUDIO_BYTES, VOCABULAIRE_CONTEXTE, AudioInvalidError, AudioService,
    AudioTooLargeError, NormalisationError, detecter_type,
)
from app.services.llm_client import AudioUnavailableError, ReplayLLMClient, Transcription

WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 40
WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 40
OGG = b"OggS\x00" + b"\x00" * 40
MP4 = b"\x00\x00\x00\x18ftypisom" + b"\x00" * 40
MP3 = b"ID3\x03" + b"\x00" * 40
SECRET = b"SECRETAUDIOPAYLOAD"


def run(coro):
    return asyncio.run(coro)


def tmp_entries():
    return {p.name for p in Path(tempfile.gettempdir()).glob("audio_*")}


@pytest.mark.parametrize("blob,t", [(WAV, "wav"), (WEBM, "webm"), (OGG, "ogg"), (MP4, "mp4"), (MP3, "mpeg")])
def test_types_par_octets(blob, t):
    assert AudioService(ReplayLLMClient()).valider(blob) == t
    assert detecter_type(blob) == t


def test_rejets():
    svc = AudioService(ReplayLLMClient())
    with pytest.raises(AudioTooLargeError):
        svc.valider(WAV + b"\x00" * MAX_AUDIO_BYTES)
    with pytest.raises(AudioInvalidError):
        svc.valider(b"ceci est du texte renomme .webm")
    with pytest.raises(AudioInvalidError):
        svc.valider(b"")


def test_normalisation_directe_sans_ffmpeg():
    async def boom(cmd):
        raise AssertionError("ffmpeg ne doit pas etre appele")
    assert run(AudioService(ReplayLLMClient(), runner=boom).normaliser(WAV)) == WAV


def test_normalisation_runner_injecte_et_nettoyage():
    seen = {}

    async def ok(cmd):
        seen["src"] = cmd[cmd.index("-i") + 1]
        assert Path(seen["src"]).exists()
        return 0, WAV
    before = tmp_entries()
    assert run(AudioService(ReplayLLMClient(), runner=ok).normaliser(WEBM)) == WAV
    assert not Path(seen["src"]).exists() and tmp_entries() == before

    async def ko(cmd):
        return 1, b""
    with pytest.raises(NormalisationError):
        run(AudioService(ReplayLLMClient(), runner=ko).normaliser(WEBM))
    assert tmp_entries() == before


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg absent")
def test_ffmpeg_reel(tmp_path):
    wav = tmp_path / "a.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=0.3", str(wav)], check=True)
    webm = tmp_path / "a.m4a"
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(wav), "-c:a", "aac", "-f", "mp4", str(webm)], check=True)
    before = tmp_entries()
    out = run(AudioService(ReplayLLMClient()).normaliser(webm.read_bytes()))
    assert detecter_type(out) == "wav" and tmp_entries() == before
    with pytest.raises(NormalisationError):
        run(AudioService(ReplayLLMClient()).normaliser(WEBM))


def test_transcription_ok_et_parametres(monkeypatch):
    monkeypatch.setenv("MISTRAL_STT_MODEL", "stt-test")
    recu = {}

    class Fake(ReplayLLMClient):
        async def transcribe(self, audio, model=None, langue=None, vocabulaire_contexte=None, timeout=20):
            recu.update(model=model, langue=langue, vocab=vocabulaire_contexte)
            return Transcription("j'utilise SAP EWM", "fr")
    r = run(AudioService(Fake()).transcrire(WAV, "fr"))
    assert r.status == "ok" and r.transcript == "j'utilise SAP EWM" and not r.propose_mode_texte
    assert recu == {"model": "stt-test", "langue": "fr", "vocab": VOCABULAIRE_CONTEXTE}
    assert {"WMS", "SAP EWM", "Manhattan", "CACES", "Reflex", "picking"} <= set(VOCABULAIRE_CONTEXTE)


@pytest.mark.parametrize("texte,statut", [("", "silence"), ("   ", "silence"), ("...", "inintelligible"),
                                          ("[inaudible]", "inintelligible"), ("?", "inintelligible")])
def test_silence_inintelligible_relance_puis_texte(texte, statut):
    r1 = run(AudioService(ReplayLLMClient(transcriptions=[Transcription(texte)])).transcrire(WAV))
    assert (r1.status, r1.transcript, r1.relancer, r1.propose_mode_texte) == (statut, "", True, False)
    r2 = run(AudioService(ReplayLLMClient(transcriptions=[Transcription(texte)])).transcrire(WAV, echecs_precedents=1))
    assert r2.propose_mode_texte and not r2.relancer


def test_erreur_et_timeout_nettoient(monkeypatch):
    import app.services.audio_service as mod
    monkeypatch.setattr(mod, "TRANSCRIPTION_TIMEOUT_S", 0.05)

    async def runner(cmd):
        return 0, WAV

    class Lent(ReplayLLMClient):
        async def transcribe(self, *a, **k):
            await asyncio.sleep(2)
    before = tmp_entries()
    with pytest.raises(AudioUnavailableError):
        run(AudioService(Lent(), runner=runner).transcrire(WEBM))
    with pytest.raises(AudioUnavailableError):
        run(AudioService(ReplayLLMClient(transcriptions=[RuntimeError("x")]), runner=runner).transcrire(WEBM))
    assert tmp_entries() == before


def test_logs_sans_audio(caplog):
    async def ko(cmd):
        raise RuntimeError(SECRET.decode())
    caplog.set_level(logging.DEBUG)
    with pytest.raises(NormalisationError) as ei:
        run(AudioService(ReplayLLMClient(), runner=ko).normaliser(WEBM + SECRET))
    assert SECRET.decode() not in caplog.text and SECRET.decode() not in str(ei.value)

    class Ko(ReplayLLMClient):
        async def transcribe(self, audio, **k):
            raise RuntimeError(repr(audio))
    with pytest.raises(AudioUnavailableError):
        run(AudioService(Ko()).transcrire(WAV + SECRET))
    assert SECRET.decode() not in caplog.text and "RIFF" not in caplog.text

