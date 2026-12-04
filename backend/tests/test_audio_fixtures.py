"""Vérifie les fixtures vocales elles-mêmes et leur rejeu via ReplayLLMClient (18.18, 18.19)."""
import pytest

from app.services.llm_client import AudioUnavailableError, TTSUnavailableError
from tests import audio_fixtures as af


def _has_magic(fmt: str, data: bytes) -> bool:
    sigs = af.MAGIC[fmt]
    if fmt == "wav":
        return all(data[o:o + len(m)] == m for o, m in sigs)
    return any(data[o:o + len(m)] == m for o, m in sigs)


def test_valid_audio_magic_bytes_and_size(valid_audio_file):
    fmt, data, mime = valid_audio_file
    assert mime.startswith("audio/")
    assert 0 < len(data) < 50 * 1024
    assert _has_magic(fmt, data)


def test_silence_is_wav_of_zeros(silence_audio):
    data, mime = silence_audio
    assert mime == "audio/wav" and data[:4] == b"RIFF" and data[8:12] == b"WAVE"
    assert set(data[44:]) == {0}


def test_invalid_audio_has_no_audio_magic(invalid_audio_file):
    _, data, _ = invalid_audio_file
    assert not any(_has_magic(f, data) for f in af.MAGIC)


def test_oversize_blob_exceeds_limit():
    assert len(af.make_oversize_blob()) > af.MAX_AUDIO_BYTES


@pytest.mark.parametrize("scenario", sorted(af.STT_RESPONSES))
async def test_stt_replay_scenarios(scenario):
    client = af.replay_stt(scenario)
    res = await client.transcribe(af.valid_audio("wav")[0])
    assert res == af.STT_RESPONSES[scenario]
    assert client.calls[0][0] == "transcribe"


async def test_stt_scenario_content():
    assert af.STT_RESPONSES["empty"].text == ""
    assert len(af.STT_RESPONSES["long"].text) > 2000
    assert af.STT_RESPONSES["foreign"].language != "fr"
    assert "ignore" in af.STT_RESPONSES["injection"].text.lower()


@pytest.mark.parametrize("scenario", sorted(af.STT_FAILURES))
async def test_stt_failure_scenarios(scenario):
    with pytest.raises(AudioUnavailableError):
        await af.replay_stt(scenario).transcribe(b"x")


async def test_tts_replay_dummy_bytes():
    res = await af.replay_tts("dummy").synthesize("Bonjour")
    assert res.audio == af.TTS_DUMMY_BYTES and res.format == "mp3"


@pytest.mark.parametrize("scenario", sorted(af.TTS_FAILURES))
async def test_tts_failure_scenarios(scenario):
    with pytest.raises(TTSUnavailableError):
        await af.replay_tts(scenario).synthesize("Bonjour")
