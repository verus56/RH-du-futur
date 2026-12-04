"""Property 17 : validation du type réel de l'Enregistrement (octets d'en-tête, pas Content-Type).

Feature: rh-du-futur-recrutement, Property 17: Validation du type réel de l'Enregistrement
**Validates: Requirements 11.20, 14.20**
"""
from __future__ import annotations

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from app.middleware_rate_limit import RateLimitMiddleware
from app.services.audio_service import (
    MAX_AUDIO_BYTES,
    AudioInvalidError,
    AudioService,
    AudioTooLargeError,
)
from tests.audio_fixtures import STT_RESPONSES, make_oversize_blob, valid_audio
from tests.test_entretien_audio import AudioFakeLLM, consent, post_audio
from tests.test_entretien import inviter, make_env

PBT = settings(max_examples=100, deadline=None, suppress_health_check=list(HealthCheck))

TAIL = st.binary(max_size=64)
FILENAMES = st.sampled_from(["a.webm", "a.pdf", "a.exe", "a.txt", "a", "a.mp3", "a.png"])
MIMES = st.sampled_from(["audio/webm", "application/pdf", "text/plain", "image/png",
                         "application/octet-stream", "audio/wav", "audio/mpeg"])


@st.composite
def valid_blobs(draw):
    tail = draw(TAIL)
    kind = draw(st.sampled_from(["webm", "ogg", "mp4", "wav", "mpeg_id3", "mpeg_ff"]))
    if kind == "webm":
        return "webm", b"\x1a\x45\xdf\xa3" + tail
    if kind == "ogg":
        return "ogg", b"OggS" + tail
    if kind == "mp4":
        pre = draw(st.binary(min_size=4, max_size=4).filter(  # exclut les préfixes d'autres formats
            lambda p: p not in (b"\x1a\x45\xdf\xa3", b"OggS", b"RIFF") and p[:3] != b"ID3"
            and not (p[0] == 0xFF and (p[1] & 0xE0) == 0xE0)))
        return "mp4", pre + b"ftyp" + tail + b"\x00" * 4
    if kind == "wav":
        size = draw(st.binary(min_size=4, max_size=4))
        return "wav", b"RIFF" + size + b"WAVE" + tail
    if kind == "mpeg_id3":
        return "mpeg", b"ID3" + tail
    return "mpeg", draw(st.sampled_from([b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"])) + tail


def _has_valid_header(b: bytes) -> bool:
    return (
        b[:4] == b"\x1a\x45\xdf\xa3" or b[:4] == b"OggS" or b[4:8] == b"ftyp"
        or (b[:4] == b"RIFF" and b[8:12] == b"WAVE") or b[:3] == b"ID3"
        or (len(b) >= 2 and b[0] == 0xFF and (b[1] & 0xE0) == 0xE0)
    )


STRUCTURED_INVALID = [
    b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n1 0 obj",
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR",
    b"MZ\x90\x00\x03\x00\x00\x00",  # exécutable Windows
    b"\x7fELF\x02\x01\x01\x00",  # exécutable Linux
    b"\xca\xfe\xba\xbe\x00\x00\x00\x34",  # Mach-O / classe Java
    b"GIF89a\x01\x00\x01\x00",
    b"PK\x03\x04\x14\x00",
    b"RIFF\x00\x00\x00\x00AVI LIST",  # RIFF non WAVE
    b"Bonjour, ceci est du texte renomme en .webm",
]


@st.composite
def invalid_blobs(draw):
    if draw(st.booleans()):
        return draw(st.sampled_from(STRUCTURED_INVALID)) + draw(TAIL)
    blob = draw(st.binary(min_size=1, max_size=200).filter(lambda b: not _has_valid_header(b)))
    return blob


def _valider(blob: bytes) -> str:
    return AudioService(llm=None).valider(blob)  # type: ignore[arg-type]


@PBT
@given(valid_blobs(), FILENAMES, MIMES)
def test_entetes_valides_acceptes_quels_que_soient_nom_et_mime(item, _nom, _mime):
    """Property 17 — en-tête valide + queue aléatoire : accepté (nom/MIME sans effet)."""
    attendu, blob = item
    assert _valider(blob) == attendu


@PBT
@given(invalid_blobs(), FILENAMES, MIMES)
def test_entetes_invalides_rejetes(blob, _nom, _mime):
    """Property 17 — sans en-tête valide (aléatoire, PDF, PNG, exécutables, texte) : rejeté."""
    with pytest.raises(AudioInvalidError):
        _valider(blob)


def test_vide_rejete():
    with pytest.raises(AudioInvalidError):
        _valider(b"")


@PBT
@given(st.sampled_from([-1, 0, 1]), st.sampled_from(["webm", "ogg", "wav", "mpeg"]))
def test_frontiere_5_mo(delta, fmt):
    """Property 17 — exactement 5 Mo accepté, 5 Mo + 1 rejeté (en-tête valide)."""
    heads = {"webm": b"\x1a\x45\xdf\xa3", "ogg": b"OggS", "wav": b"RIFF\x00\x00\x00\x00WAVE", "mpeg": b"ID3"}
    n = MAX_AUDIO_BYTES + delta
    blob = heads[fmt] + b"\x00" * (n - len(heads[fmt]))
    assert len(blob) == n
    if delta <= 0:
        assert _valider(blob) == fmt
    else:
        with pytest.raises(AudioTooLargeError):
            _valider(blob)


def test_taille_excessive_avec_entete_invalide_rejetee():
    with pytest.raises(AudioInvalidError):
        _valider(b"\x00" * (MAX_AUDIO_BYTES + 1))
    with pytest.raises(AudioInvalidError):
        _valider(b"\x00" * MAX_AUDIO_BYTES)


# --------------------------------------------------------------------------- via la vraie route POST /audio
class CountingLLM(AudioFakeLLM):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.stt_calls = 0

    async def transcribe(self, *a, **kw):
        self.stt_calls += 1
        return await super().transcribe(*a, **kw)


def _init_sans_limite(orig):
    def init(self, app, limit=30, *a, **kw):
        orig(self, app, 10**9, *a, **kw)

    return init


@pytest.fixture
def route_env(monkeypatch):
    monkeypatch.setenv("MISTRAL_API_KEY", "test-key")
    monkeypatch.setenv("MISTRAL_STT_MODEL", "stt")
    monkeypatch.setenv("MISTRAL_TTS_MODEL", "tts")
    # Le limiteur 30 req/min est testé ailleurs ; on le désactive pour les centaines d'exemples.
    monkeypatch.setattr(RateLimitMiddleware, "__init__", _init_sans_limite(RateLimitMiddleware.__init__))
    llm = CountingLLM(stt=[])
    http, _engine, cid = make_env(llm)
    token = inviter(http, cid)
    consent(http, token)
    return http, token, llm


def test_route_type_invalide_422_sans_appel_stt(route_env):
    http, token, llm = route_env

    @PBT
    @given(invalid_blobs(), FILENAMES, MIMES)
    def run(blob, nom, mime):
        r = http.post(f"/api/entretien/{token}/audio", files={"audio": (nom, blob, mime)})
        assert r.status_code == 422
        assert r.json()["propose_mode_texte"] is True

    run()
    assert llm.stt_calls == 0


def test_route_vide_et_trop_gros_422_sans_appel_stt(route_env):
    http, token, llm = route_env
    assert post_audio(http, token, b"", "audio/wav").status_code == 422
    r = post_audio(http, token, make_oversize_blob(1), "audio/wav")
    assert r.status_code == 422 and r.json()["code"] == "audio_trop_volumineux"
    assert llm.stt_calls == 0


def test_route_wav_valide_accepte_malgre_mime_et_extension_trompeurs(route_env):
    http, token, llm = route_env
    blob, _ = valid_audio("wav")

    @PBT
    @given(FILENAMES, MIMES)
    def run(nom, mime):
        llm.stt = [STT_RESPONSES["normal"]]
        r = http.post(f"/api/entretien/{token}/audio", files={"audio": (nom, blob, mime)})
        assert r.status_code == 200
        assert r.json()["statut"] == "ok"

    before = llm.stt_calls
    run()
    assert llm.stt_calls > before
