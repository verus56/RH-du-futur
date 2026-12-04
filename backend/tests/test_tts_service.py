import asyncio

import pytest

from app.services.llm_client import AudioSynthese, ReplayLLMClient, TTSUnavailableError
from app.services.tts_service import TTSService, media_type


def _client(n=10):
    return ReplayLLMClient(syntheses=[AudioSynthese(audio=bytes([i]) * 4) for i in range(n)])


def _n(client):
    return sum(1 for c in client.calls if c[0] == "synthesize")


async def test_cache_fixe_par_langue():
    c = _client()
    s = TTSService(c, model="m")
    a1 = await s.audio_pour_question("q1", "Bonjour", "fr", fixe=True)
    a2 = await s.audio_pour_question("q1", "Bonjour", "fr", fixe=True)
    assert a1 is a2 and _n(c) == 1
    await s.audio_pour_question("q1", "Hello", "en", fixe=True)
    await s.audio_pour_question("q1", "Hello", "en", fixe=True)
    assert _n(c) == 2
    assert media_type(a1) == "audio/mpeg"


async def test_pas_de_cache_personnalise_ni_cloture():
    c = _client()
    s = TTSService(c, model="m")
    await s.audio_pour_question("q9", "Perso", "fr", fixe=False)
    await s.audio_pour_question("q9", "Perso", "fr", fixe=False)
    await s.audio_pour_texte("Merci", "fr")
    await s.audio_pour_texte("Merci", "fr")
    assert _n(c) == 4


async def test_echec_tts_et_non_cache():
    c = ReplayLLMClient(syntheses=[TTSUnavailableError("x"), AudioSynthese(audio=b"ok")])
    s = TTSService(c, model="m")
    with pytest.raises(TTSUnavailableError):
        await s.audio_pour_question("q1", "Bonjour", "fr", fixe=True)
    assert (await s.audio_pour_question("q1", "Bonjour", "fr", fixe=True)).audio == b"ok"


async def test_timeout_devient_tts_unavailable():
    class Lent:
        async def synthesize(self, texte, model=None, langue=None, timeout=20):
            await asyncio.sleep(1)

    with pytest.raises(TTSUnavailableError):
        await TTSService(Lent(), model="m", timeout=0.05).audio_pour_texte("Salut", "fr")


async def test_single_flight_concurrent():
    calls = 0

    class Lent:
        async def synthesize(self, texte, model=None, langue=None, timeout=20):
            nonlocal calls
            calls += 1
            await asyncio.sleep(0.05)
            return AudioSynthese(audio=b"x")

    s = TTSService(Lent(), model="m")
    res = await asyncio.gather(*[s.audio_pour_question("q1", "Bonjour", "fr", True) for _ in range(8)])
    assert calls == 1 and all(r is res[0] for r in res)


async def test_texte_different_des_sous_titres_refuse():
    s = TTSService(_client(), model="m")
    with pytest.raises(ValueError):
        await s.audio_pour_question("q1", "Bonjour", "fr", True, texte_affiche="Bonjour ")
