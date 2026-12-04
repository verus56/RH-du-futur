"""Property 19 : confinement du contenu audio au service de transcription configuré.

Feature: rh-du-futur-recrutement, Property 19: Confinement du contenu audio au service de transcription configuré
**Validates: Requirements 15.11**

Le client LLM est remplacé par un double qui enregistre chaque appel (méthode + arguments) ;
socket / httpx / urllib sont piégés : toute tentative sortante hors double fait échouer le test.
L'audio ne doit apparaître que dans les arguments de ``transcribe`` (avec ``MISTRAL_STT_MODEL``),
jamais dans un prompt ``complete_structured`` (y compris sur le chemin de la transcription
confirmée) ni dans ``synthesize``. Un contrôle statique (ast) borne les modules autorisés à
référencer des bibliothèques réseau.
"""
from __future__ import annotations

import ast
import base64
import socket
import urllib.request
from pathlib import Path
from unittest.mock import patch

import httpx
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.routes.entretien import get_audio_service
from app.services.audio_service import AudioService
from app.services.llm_client import AudioSynthese, Transcription, get_llm_client
from tests.audio_fixtures import TTS_DUMMY_BYTES
from tests.test_entretien import FakeLLM, inviter, make_env

HEADERS = {
    "webm": b"\x1a\x45\xdf\xa3",
    "ogg": b"OggS",
    "mp4": b"\x00\x00\x00\x18ftypisom",
    "wav": b"RIFF\x00\x00\x00\x00WAVE",
    "mpeg": b"ID3\x03\x00\x00\x00\x00\x00\x00",
}
TRANSCRIPT = "J'ai géré une équipe de douze préparateurs sur un entrepôt."


class InstrumentedLLM(FakeLLM):
    """Enregistre chaque appel : (méthode, args, kwargs)."""

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[str, tuple, dict]] = []

    async def complete_structured(self, prompt, json_schema, model=None, timeout=20.0):
        self.calls.append(("complete_structured", (prompt, json_schema), {"model": model}))
        return await super().complete_structured(prompt, json_schema, model=model, timeout=timeout)

    async def transcribe(self, audio, model=None, langue=None, vocabulaire_contexte=None, timeout=20.0):
        self.calls.append(("transcribe", (audio,), {"model": model, "langue": langue,
                                                     "vocabulaire_contexte": vocabulaire_contexte}))
        return Transcription(text=TRANSCRIPT, language="fr")

    async def synthesize(self, texte, model=None, langue=None, timeout=20.0):
        self.calls.append(("synthesize", (texte,), {"model": model, "langue": langue}))
        return AudioSynthese(audio=TTS_DUMMY_BYTES, format="mp3")


def _runner_marqueur(blob_ref: dict):
    """Faux ffmpeg : sortie WAV contenant le blob d'origine (le marqueur reste traçable)."""
    async def run(cmd):
        with open(cmd[cmd.index("-i") + 1], "rb") as fh:
            return 0, b"RIFF\x00\x00\x00\x00WAVE" + fh.read()
    return run


def _formes(marqueur: bytes) -> list[str]:
    return [repr(marqueur), repr(marqueur)[2:-1], marqueur.hex(), marqueur.hex().upper(),
            base64.b64encode(marqueur).decode(), marqueur.decode("latin-1")]


def _contient(valeur, marqueur: bytes) -> bool:
    """Le marqueur apparaît-il dans la valeur (octets ou texte, récursivement) ?"""
    if isinstance(valeur, (bytes, bytearray, memoryview)):
        return marqueur in bytes(valeur)
    if isinstance(valeur, str):
        return any(f in valeur for f in _formes(marqueur))
    if isinstance(valeur, dict):
        return any(_contient(k, marqueur) or _contient(v, marqueur) for k, v in valeur.items())
    if isinstance(valeur, (list, tuple, set)):
        return any(_contient(v, marqueur) for v in valeur)
    return False


def _est_local(adresse) -> bool:
    hote = adresse[0] if isinstance(adresse, tuple) and adresse else adresse
    return hote in ("127.0.0.1", "::1", "localhost", "0.0.0.0", "") or not isinstance(hote, str)


class ReseauPiege:
    """Piège les sorties réseau réelles ; les connexions loopback restent permises
    (socketpair Windows de l'event loop, transport ASGI du TestClient)."""

    def __init__(self) -> None:
        self.tentatives: list[str] = []

    def __enter__(self):
        piege = self
        connect, connect_ex = socket.socket.connect, socket.socket.connect_ex
        getaddr = socket.getaddrinfo

        def _connect(s, adresse, *a, **k):
            if not _est_local(adresse):
                piege.tentatives.append(f"socket.connect {adresse!r}")
                raise OSError("réseau interdit")
            return connect(s, adresse, *a, **k)

        def _connect_ex(s, adresse, *a, **k):
            if not _est_local(adresse):
                piege.tentatives.append(f"socket.connect_ex {adresse!r}")
                raise OSError("réseau interdit")
            return connect_ex(s, adresse, *a, **k)

        def _getaddr(hote, *a, **k):
            if not _est_local((hote,)):
                piege.tentatives.append(f"getaddrinfo {hote!r}")
                raise OSError("DNS interdit")
            return getaddr(hote, *a, **k)

        def _interdit(nom):
            def f(*a, **k):
                piege.tentatives.append(nom)
                raise OSError("réseau interdit")
            return f

        async def _interdit_async(*a, **k):
            piege.tentatives.append("httpx.AsyncHTTPTransport")
            raise OSError("réseau interdit")

        self._patchs = [
            patch.object(socket.socket, "connect", _connect),
            patch.object(socket.socket, "connect_ex", _connect_ex),
            patch.object(socket, "getaddrinfo", _getaddr),
            patch.object(socket, "create_connection", _interdit("socket.create_connection")),
            patch.object(httpx.HTTPTransport, "handle_request", _interdit("httpx.HTTPTransport")),
            patch.object(httpx.AsyncHTTPTransport, "handle_async_request", _interdit_async),
            patch.object(urllib.request, "urlopen", _interdit("urllib.request.urlopen")),
        ]
        for p in self._patchs:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in reversed(self._patchs):
            p.stop()


@settings(max_examples=100, deadline=None,
          suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow])
@given(
    fmt=st.sampled_from(sorted(HEADERS)),
    marqueur=st.binary(min_size=24, max_size=64),
    queue=st.binary(max_size=1024),
    modele=st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789-", min_size=3, max_size=24),
    nb_envois=st.integers(min_value=1, max_value=2),
)
def test_property_19_audio_confine_au_stt_configure(fmt, marqueur, queue, modele, nb_envois):
    """Feature: rh-du-futur-recrutement, Property 19: Confinement du contenu audio au service de transcription configuré."""
    blob = HEADERS[fmt] + marqueur + queue
    env = {"MISTRAL_API_KEY": "test-key", "MISTRAL_STT_MODEL": modele, "MISTRAL_TTS_MODEL": "tts"}
    with patch.dict("os.environ", env):
        llm = InstrumentedLLM()
        http, engine, cid = make_env(llm)
        token = inviter(http, cid)
        app = http.app
        app.dependency_overrides[get_audio_service] = lambda: AudioService(llm, runner=_runner_marqueur({}))
        app.dependency_overrides[get_llm_client] = lambda: llm
        with ReseauPiege() as piege:
            assert http.post(f"/api/entretien/{token}/consentement-vocal",
                             json={"consentement": True}).status_code == 200
            for _ in range(nb_envois):
                r = http.post(f"/api/entretien/{token}/audio",
                              files={"audio": ("rec", blob, "application/octet-stream")})
                assert r.status_code == 200, r.text
                assert r.json()["transcript"] == TRANSCRIPT
                assert marqueur not in r.content
            # transcription confirmée -> pipeline texte (complete_structured), puis TTS
            r = http.post(f"/api/entretien/{token}/messages",
                          json={"message": TRANSCRIPT, "input_mode": "voice"})
            assert r.status_code == 200, r.text
            assert marqueur not in r.content
            http.get(f"/api/entretien/{token}/questions/1/audio")
        engine.dispose()

        assert piege.tentatives == [], piege.tentatives
        transcribes = [c for c in llm.calls if c[0] == "transcribe"]
        assert len(transcribes) == nb_envois
        for nom, args, kwargs in llm.calls:
            if nom == "transcribe":
                assert kwargs["model"] == modele  # MISTRAL_STT_MODEL
                assert isinstance(args[0], bytes) and marqueur in args[0]
            else:
                assert not _contient(args, marqueur), f"audio fuité dans {nom}"
                assert not _contient(kwargs, marqueur), f"audio fuité dans {nom}"
        assert any(c[0] == "complete_structured" for c in llm.calls)  # chemin transcription confirmée
        assert not any(_contient(p, marqueur) for p in llm.prompts)


# --------------------------------------------------------------------------- contrôle statique
APP = Path(__file__).resolve().parents[1] / "app"
MODULES_AUTORISES = {"audio_service.py", "llm_client.py", "entretien.py"}
BIBLIOTHEQUES_RESEAU = {"socket", "httpx", "urllib", "urllib3", "requests", "aiohttp", "http",
                        "mistralai", "websockets", "ftplib", "smtplib", "telnetlib", "ssl", "grpc"}


def _refs_reseau(chemin: Path) -> set[str]:
    arbre = ast.parse(chemin.read_text(encoding="utf-8"))
    trouves: set[str] = set()
    for n in ast.walk(arbre):
        if isinstance(n, ast.Import):
            trouves |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
            trouves.add(n.module.split(".")[0])
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "__import__":
            trouves.add("__import__")
    return trouves & (BIBLIOTHEQUES_RESEAU | {"__import__"})


def test_property_19_statique_aucun_module_hors_liste_ne_touche_le_reseau():
    """Feature: rh-du-futur-recrutement, Property 19: contrôle statique des importations réseau."""
    fautifs = {}
    for chemin in APP.rglob("*.py"):
        if chemin.name in MODULES_AUTORISES:
            continue
        refs = _refs_reseau(chemin)
        if refs:
            fautifs[str(chemin.relative_to(APP))] = refs
    assert fautifs == {}, fautifs
    # les modules autorisés n'importent de bibliothèque réseau que dans llm_client.py (SDK)
    for nom in ("audio_service.py", "entretien.py"):
        for chemin in APP.rglob(nom):
            assert _refs_reseau(chemin) == set(), chemin
