"""Tests du LLMClient avec un faux SDK (aucun appel réseau)."""

import base64
from types import SimpleNamespace

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.health import router as health_router
from app.middleware_rate_limit import RateLimitMiddleware
from app.services.llm_client import (
    AudioUnavailableError,
    LLMApiKeyMissingError,
    LLMClient,
    LLMUnavailableError,
    MistralLLMClient,
    ReplayLLMClient,
    Transcription,
    TTSUnavailableError,
    get_llm_client,
    register_llm_error_handlers,
)


class Out(BaseModel):
    a: int


def _chat_resp(content):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


class FakeSDK:
    def __init__(self, chat_items=(), stt=None, tts=None):
        self.chat_items = list(chat_items)
        self.n = 0
        outer = self

        async def chat_complete(**kw):
            outer.n += 1
            outer.last = kw
            item = outer.chat_items.pop(0)
            if isinstance(item, Exception):
                raise item
            return _chat_resp(item)

        async def stt_complete(**kw):
            outer.stt_kw = kw
            if isinstance(stt, Exception):
                raise stt
            return SimpleNamespace(text="bonjour WMS", language="fr")

        async def tts_complete(**kw):
            if isinstance(tts, Exception):
                raise tts
            return SimpleNamespace(audio_data=base64.b64encode(b"MP3").decode())

        self.chat = SimpleNamespace(complete_async=chat_complete)
        self.audio = SimpleNamespace(
            transcriptions=SimpleNamespace(complete_async=stt_complete),
            speech=SimpleNamespace(complete_async=tts_complete),
        )


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("MISTRAL_API_KEY", "secret-key")
    monkeypatch.setenv("MISTRAL_STT_MODEL", "stt-x")
    monkeypatch.setenv("MISTRAL_TTS_MODEL", "tts-x")


def client_with(sdk):
    return MistralLLMClient(sdk_factory=lambda key: sdk)


async def test_structured_ok_and_json_schema_format():
    sdk = FakeSDK(['{"a": 1}'])
    out = await client_with(sdk).complete_structured("p", Out)
    assert out == {"a": 1}
    assert sdk.last["response_format"]["type"] == "json_schema"


async def test_structured_single_retry_on_schema_failure():
    sdk = FakeSDK(['{"a": "x"}', '{"a": 2}'])
    assert await client_with(sdk).complete_structured("p", Out) == {"a": 2}
    assert sdk.n == 2


async def test_structured_gives_up_after_one_retry():
    sdk = FakeSDK(['{"a": "x"}', "nope", '{"a": 3}'])
    with pytest.raises(LLMUnavailableError):
        await client_with(sdk).complete_structured("p", Out)
    assert sdk.n == 2


async def test_structured_retry_on_network_error():
    sdk = FakeSDK([ConnectionError("down"), '{"a": 5}'])
    assert await client_with(sdk).complete_structured("p", Out) == {"a": 5}


async def test_missing_key_raises_without_network(monkeypatch):
    monkeypatch.delenv("MISTRAL_API_KEY")

    def boom(_key):
        raise AssertionError("SDK must not be built")

    c = MistralLLMClient(sdk_factory=boom)
    with pytest.raises(LLMApiKeyMissingError):
        await c.complete_structured("p", Out)
    with pytest.raises(LLMApiKeyMissingError):
        await c.transcribe(b"x")
    with pytest.raises(LLMApiKeyMissingError):
        await c.synthesize("t")


async def test_transcribe_and_synthesize_ok():
    sdk = FakeSDK()
    c = client_with(sdk)
    t = await c.transcribe(b"audio", langue="fr", vocabulaire_contexte=["WMS"])
    assert t == Transcription(text="bonjour WMS", language="fr")
    assert sdk.stt_kw["context_bias"] == ["WMS"] and sdk.stt_kw["model"] == "stt-x"
    assert (await c.synthesize("salut")).audio == b"MP3"


async def test_audio_errors_are_typed_and_hide_key():
    c = client_with(FakeSDK(stt=TimeoutError("secret-key"), tts=RuntimeError("secret-key")))
    with pytest.raises(AudioUnavailableError) as e1:
        await c.transcribe(b"x")
    with pytest.raises(TTSUnavailableError) as e2:
        await c.synthesize("x")
    assert "secret-key" not in str(e1.value) + str(e2.value)


def _app():
    app = FastAPI()
    register_llm_error_handlers(app)
    app.include_router(health_router)

    @app.post("/api/x")
    async def x(llm: LLMClient = Depends(get_llm_client)):
        return await llm.complete_structured("p", Out)

    return app


def test_route_returns_503_without_key(monkeypatch):
    monkeypatch.delenv("MISTRAL_API_KEY")
    r = TestClient(_app()).post("/api/x")
    assert r.status_code == 503
    assert TestClient(_app()).get("/api/health").json()["mistral_api_key_present"] is False


def test_dependency_override_replays_and_health_has_no_key_value():
    app = _app()
    app.dependency_overrides[get_llm_client] = lambda: ReplayLLMClient(structured=[{"a": 7}])
    tc = TestClient(app)
    assert tc.post("/api/x").json() == {"a": 7}
    h = tc.get("/api/health")
    assert {k: v for k, v in h.json().items() if k != "database"} == {
        "status": "ok",
        "mistral_api_key_present": True,
    }
    assert "secret-key" not in h.text


def test_rate_limit_30_per_minute_per_ip_on_public_routes():
    app = FastAPI()
    app.add_middleware(RateLimitMiddleware, limit=30, window_s=60.0)

    @app.get("/api/entretien/t")
    def a():
        return {}

    @app.get("/api/other")
    def b():
        return {}

    tc = TestClient(app)
    assert all(tc.get("/api/entretien/t").status_code == 200 for _ in range(30))
    assert tc.get("/api/entretien/t").status_code == 429
    assert tc.get("/api/other").status_code == 200


def test_real_app_starts_without_key_and_health_hides_key(monkeypatch, tmp_path):
    from app.main import create_app

    monkeypatch.delenv("MISTRAL_API_KEY")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 't.db'}")
    with TestClient(create_app()) as tc:  # lifespan = démarrage
        assert tc.get("/").status_code == 200
        h = tc.get("/api/health")
        assert h.json()["mistral_api_key_present"] is False
    monkeypatch.setenv("MISTRAL_API_KEY", "secret-key")
    with TestClient(create_app()) as tc:
        h = tc.get("/api/health")
        assert h.json()["mistral_api_key_present"] is True
        assert "secret-key" not in h.text


async def test_missing_key_error_is_explicit_and_makes_no_network_call(monkeypatch):
    import socket

    monkeypatch.delenv("MISTRAL_API_KEY")

    def no_net(*a, **k):
        raise AssertionError("network call attempted")

    monkeypatch.setattr(socket.socket, "connect", no_net)
    with pytest.raises(LLMApiKeyMissingError, match="MISTRAL_API_KEY"):
        await MistralLLMClient().complete_structured("p", Out)
