"""Property 15 : suppression systématique de l'audio.

Feature: rh-du-futur-recrutement, Property 15: Suppression systématique de l'audio
**Validates: Requirements 11.19, 15.9, 18.21**

Quelles que soient la nature du blob et l'issue de la transcription (ok, vide, erreur,
timeout), après un appel à ``POST /api/entretien/{token}/audio`` : aucun fichier nouveau dans
le répertoire temporaire, aucun octet audio en base, aucun octet audio dans les journaux.
"""
from __future__ import annotations

import asyncio
import base64
import logging
import os
import tempfile
from unittest.mock import patch

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy import text
from sqlmodel import SQLModel

from app.routes.entretien import get_audio_service
from app.services.audio_service import AudioService
from app.services.llm_client import AudioUnavailableError, Transcription, get_llm_client
from tests.audio_fixtures import STT_RESPONSES
from tests.test_entretien import FakeLLM, inviter, make_env

HEADERS = {
    "webm": b"\x1a\x45\xdf\xa3",
    "ogg": b"OggS",
    "mp4": b"\x00\x00\x00\x18ftypisom",
    "wav": b"RIFF\x00\x00\x00\x00WAVE",
    "mpeg": b"ID3\x03\x00\x00\x00\x00\x00\x00",
    "invalide": b"NOPE",  # type réel inconnu -> 422
}
MIMES = ["audio/webm", "audio/wav", "audio/ogg", "audio/mp4", "audio/mpeg", "application/pdf"]
OUTCOMES = ["ok", "empty", "error", "timeout"]
RUNNERS = ["ok", "echec_code", "exception"]


class SttFake(FakeLLM):
    def __init__(self, outcome: str) -> None:
        super().__init__()
        self.outcome = outcome
        self.recu: list[bytes] = []

    async def transcribe(self, audio, model=None, langue=None, vocabulaire_contexte=None, timeout=20.0):
        self.recu.append(audio)
        if self.outcome == "error":
            raise AudioUnavailableError("down")
        if self.outcome == "timeout":
            raise asyncio.TimeoutError()
        if self.outcome == "empty":
            return Transcription(text="", language="fr")
        return STT_RESPONSES["normal"]


def _runner(mode: str):
    """Faux ffmpeg : le fichier source existe pendant l'appel ; aucun binaire requis."""
    async def run(cmd):
        src = cmd[cmd.index("-i") + 1]
        assert os.path.exists(src)  # le fichier temporaire existe bien pendant la conversion
        if mode == "exception":
            raise OSError("ffmpeg absent")
        if mode == "echec_code":
            return 1, b""
        return 0, b"RIFF\x00\x00\x00\x00WAVEfake"
    return run


def _dump_db(engine) -> tuple[bytes, str]:
    """Contenu de toutes les tables : (octets bruts concaténés, représentation texte)."""
    brut, txt = bytearray(), []
    with engine.connect() as conn:
        for table in SQLModel.metadata.sorted_tables:
            for row in conn.execute(text(f'SELECT * FROM "{table.name}"')).fetchall():
                txt.append(repr(tuple(row)))
                for v in row:
                    if isinstance(v, (bytes, bytearray, memoryview)):
                        brut += bytes(v)
    return bytes(brut), "\n".join(txt)


def _fichiers_tmp() -> set[str]:
    return set(os.listdir(tempfile.gettempdir()))


@settings(max_examples=100, deadline=None,
          suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow])
@given(
    fmt=st.sampled_from(sorted(HEADERS)),
    mime=st.sampled_from(MIMES),
    marqueur=st.binary(min_size=24, max_size=64),
    queue=st.binary(max_size=2048),
    outcome=st.sampled_from(OUTCOMES),
    runner=st.sampled_from(RUNNERS),
)
def test_property_15_audio_jamais_persiste(fmt, mime, marqueur, queue, outcome, runner, caplog):
    """Feature: rh-du-futur-recrutement, Property 15: Suppression systématique de l'audio."""
    blob = HEADERS[fmt] + marqueur + queue
    # répertoire temporaire privé par exemple : isole des processus concurrents (autres tests)
    with tempfile.TemporaryDirectory() as prive, patch.object(tempfile, "tempdir", prive), patch.dict(os.environ, {"MISTRAL_API_KEY": "test-key", "MISTRAL_STT_MODEL": "stt",
                                 "MISTRAL_TTS_MODEL": "tts"}):
        llm = SttFake(outcome)
        http, engine, cid = make_env(llm)
        token = inviter(http, cid)
        app = http.app
        app.dependency_overrides[get_audio_service] = lambda: AudioService(llm, runner=_runner(runner))
        app.dependency_overrides[get_llm_client] = lambda: llm
        assert http.post(f"/api/entretien/{token}/consentement-vocal",
                         json={"consentement": True}).status_code == 200

        caplog.clear()
        caplog.set_level(logging.DEBUG)
        avant = _fichiers_tmp()
        r = http.post(f"/api/entretien/{token}/audio", files={"audio": ("rec", blob, mime)})
        apres = _fichiers_tmp()

        assert r.status_code in (200, 422, 503)
        # 1) disque : aucun fichier résiduel
        assert apres - avant == set(), f"fichiers résiduels : {apres - avant}"
        # 2) base : aucune trace des octets
        brut, txt = _dump_db(engine)
        for motif in (marqueur, blob[:48]):
            assert motif not in brut
            assert repr(motif) not in txt
            assert motif.hex() not in txt.lower()
            assert base64.b64encode(motif).decode() not in txt
        # 3) journaux
        logs = "\n".join(f"{rec.name} {rec.getMessage()}" for rec in caplog.records) + caplog.text
        for motif in (marqueur, blob[:48]):
            assert repr(motif) not in logs and repr(motif)[2:-1] not in logs
            assert motif.hex() not in logs.lower()
            assert base64.b64encode(motif).decode() not in logs
            assert motif.decode("latin-1") not in logs
        # la réponse n'expose pas non plus l'audio
        assert marqueur not in r.content
        engine.dispose()

