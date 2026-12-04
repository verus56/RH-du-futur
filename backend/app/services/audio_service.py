"""Service audio : validation, normalisation (ffmpeg) et transcription (exigences 14.x, 15.9, 16.11).

Garanties :
* seul service externe recevant l'audio : ``LLMClient.transcribe`` ;
* l'audio n'est jamais journalisé ni écrit durablement : les fichiers temporaires
  (ffmpeg) sont supprimés dans un bloc ``finally`` ;
* seule la transcription (texte) est retournée.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from typing import Awaitable, Callable, Literal

from app.config import load_settings
from app.services.llm_client import AudioUnavailableError, LLMClient

logger = logging.getLogger(__name__)

MAX_AUDIO_BYTES = 5 * 1024 * 1024  # 5 Mo
MAX_DUREE_S = 65.0  # 60 s côté client + marge de tolérance
TRANSCRIPTION_TIMEOUT_S = 20.0
FFMPEG_TIMEOUT_S = 20.0

# Biais de contexte pour la reconnaissance (vocabulaire métier logistique).
VOCABULAIRE_CONTEXTE: list[str] = [
    "WMS", "SAP EWM", "Manhattan", "Reflex", "CACES", "picking", "cross-docking",
    "préparation de commandes", "réception", "expédition", "inventaire", "KPI",
    "Lean", "Kaizen", "5S", "TMS", "ERP", "RF", "gerbeur", "chariot élévateur",
    "entrepôt", "supply chain", "taux de service", "ADR",
]

# Formats acceptés directement par le service de transcription.
FORMATS_DIRECTS = {"wav", "mpeg", "ogg"}
FORMATS_SUPPORTES = {"webm", "ogg", "mp4", "wav", "mpeg"}

Statut = Literal["ok", "silence", "inintelligible"]


# --------------------------------------------------------------------------- erreurs
class AudioError(Exception):
    """Base ; les messages ne contiennent jamais de contenu audio."""


class AudioInvalidError(AudioError):
    """Type réel non supporté ou contenu corrompu -> 422."""


class AudioTooLargeError(AudioInvalidError):
    """Taille > 5 Mo -> 422 (413 possible côté route)."""


class NormalisationError(AudioError):
    """Échec de conversion ffmpeg -> 422/500 selon la route."""


# AudioUnavailableError (503) est réexportée depuis llm_client.
__all__ = [
    "AudioService", "TranscriptionResult", "AudioError", "AudioInvalidError",
    "AudioTooLargeError", "NormalisationError", "AudioUnavailableError",
    "VOCABULAIRE_CONTEXTE", "MAX_AUDIO_BYTES", "detecter_type",
]


@dataclass(frozen=True)
class TranscriptionResult:
    transcript: str
    langue_detectee: str | None
    status: Statut
    propose_mode_texte: bool
    relancer: bool = False  # True : demander de répéter (première défaillance)


# --------------------------------------------------------------------------- détection
def detecter_type(blob: bytes) -> str | None:
    """Type réel d'après les octets magiques (jamais le Content-Type ni l'extension)."""
    if blob[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    if blob[:4] == b"OggS":
        return "ogg"
    # Ordre de priorité déterministe : signatures ancrées à l'offset 0 d'abord
    # (EBML, Ogg, RIFF+WAVE, ID3, sync MPEG), puis 'ftyp' à l'offset 4 (MP4/M4A).
    # Une taille de boîte MP4 valant 'RIFF', 'ID3x' ou 0xFFEx.... (> 4 Go) est irréaliste.
    if len(blob) >= 12 and blob[:4] == b"RIFF" and blob[8:12] == b"WAVE":
        return "wav"
    if blob[:3] == b"ID3" or (len(blob) >= 2 and blob[0] == 0xFF and (blob[1] & 0xE0) == 0xE0):
        return "mpeg"
    if len(blob) >= 12 and blob[4:8] == b"ftyp":
        return "mp4"
    return None


def duree_wav_secondes(blob: bytes) -> float | None:
    """Durée d'un WAV PCM d'après son en-tête ; None si illisible (pas de rejet dans ce cas)."""
    if len(blob) < 12 or blob[:4] != b"RIFF" or blob[8:12] != b"WAVE":
        return None
    pos, byte_rate = 12, 0
    while pos + 8 <= len(blob):
        cid, size = blob[pos:pos + 4], int.from_bytes(blob[pos + 4:pos + 8], "little")
        body = pos + 8
        if cid == b"fmt " and body + 12 <= len(blob):
            byte_rate = int.from_bytes(blob[body + 8:body + 12], "little")
        elif cid == b"data":
            if byte_rate <= 0:
                return None
            # taille 0 ou 0xFFFFFFFF : flux ffmpeg sur pipe (taille inconnue) -> reste du blob
            reel = len(blob) - body
            octets = reel if size in (0, 0xFFFFFFFF) else min(size, reel)
            return octets / byte_rate
        pos = body + size + (size & 1)
    return None


# runner(cmd) -> (code_retour, stdout) ; injectable pour les tests.
Runner = Callable[[list[str]], Awaitable[tuple[int, bytes]]]


async def _runner_ffmpeg(cmd: list[str]) -> tuple[int, bytes]:
    def _run() -> tuple[int, bytes]:
        proc = subprocess.run(
            cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=FFMPEG_TIMEOUT_S, check=False,
        )
        return proc.returncode, proc.stdout

    return await asyncio.to_thread(_run)


_ALNUM = re.compile(r"[^\W_]", re.UNICODE)
_MARQUEURS = re.compile(r"^\W*[\[\(]?\s*(inaudible|inintelligible|unintelligible|\.\.\.|bruit|noise)\s*[\]\)]?\W*$", re.I)


class AudioService:
    def __init__(self, llm: LLMClient, runner: Runner | None = None,
                 ffmpeg_path: str | None = None) -> None:
        self._llm = llm
        self._runner = runner or _runner_ffmpeg
        self._ffmpeg = ffmpeg_path or shutil.which("ffmpeg") or "ffmpeg"

    # -- validation ----------------------------------------------------------
    def valider(self, blob: bytes) -> str:
        if not blob:
            raise AudioInvalidError("Enregistrement vide.")
        if len(blob) > MAX_AUDIO_BYTES:
            raise AudioTooLargeError("Enregistrement trop volumineux (maximum 5 Mo).")
        type_reel = detecter_type(blob)
        if type_reel is None or type_reel not in FORMATS_SUPPORTES:
            raise AudioInvalidError("Format audio non supporté.")
        return type_reel

    # -- normalisation -------------------------------------------------------
    async def normaliser(self, blob: bytes, type_reel: str | None = None) -> bytes:
        type_reel = type_reel or self.valider(blob)
        if type_reel in FORMATS_DIRECTS:
            return blob
        tmpdir = tempfile.mkdtemp(prefix="audio_")
        try:
            src = os.path.join(tmpdir, "in." + type_reel)
            with open(src, "wb") as fh:
                fh.write(blob)
            cmd = [self._ffmpeg, "-nostdin", "-v", "error", "-i", src,
                   "-vn", "-ac", "1", "-ar", "16000", "-f", "wav", "pipe:1"]
            try:
                code, out = await self._runner(cmd)
            except Exception as exc:
                logger.warning("Échec ffmpeg (%s)", type(exc).__name__)
                raise NormalisationError("Conversion audio impossible.") from None
            if code != 0 or not out:
                logger.warning("Échec ffmpeg (code %s)", code)
                raise NormalisationError("Conversion audio impossible.")
            return out
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    # -- transcription -------------------------------------------------------
    async def transcrire(
        self,
        blob: bytes,
        langue: str | None = None,
        vocabulaire_contexte: list[str] | None = None,
        echecs_precedents: int = 0,
    ) -> TranscriptionResult:
        type_reel = self.valider(blob)
        audio: bytes | None = None
        try:
            audio = await self.normaliser(blob, type_reel)
            duree = duree_wav_secondes(audio)  # WAV direct ou sortie ffmpeg
            if duree is not None and duree > MAX_DUREE_S:
                raise AudioTooLargeError("Enregistrement trop long (maximum 60 secondes).")
            try:
                resultat = await asyncio.wait_for(
                    self._llm.transcribe(
                        audio,
                        model=load_settings().mistral_stt_model or None,
                        langue=langue,
                        vocabulaire_contexte=(
                            VOCABULAIRE_CONTEXTE if vocabulaire_contexte is None
                            else vocabulaire_contexte
                        ),
                        timeout=TRANSCRIPTION_TIMEOUT_S,
                    ),
                    timeout=TRANSCRIPTION_TIMEOUT_S + 1,
                )
            except AudioUnavailableError:
                raise
            except Exception as exc:  # timeout ou erreur inattendue
                logger.warning("Échec transcription (%s)", type(exc).__name__)
                raise AudioUnavailableError("Transcription indisponible.") from None
        finally:
            # L'audio (original et normalisé) n'est conservé nulle part.
            audio = None
            blob = b""  # noqa: F841
        return self._classer(resultat.text, resultat.language or langue, echecs_precedents)

    @staticmethod
    def _classer(texte: str | None, langue: str | None, echecs: int) -> TranscriptionResult:
        texte = (texte or "").strip()
        if not texte:
            statut: Statut = "silence"
        elif len(_ALNUM.findall(texte)) < 2 or _MARQUEURS.match(texte):
            statut = "inintelligible"
        else:
            return TranscriptionResult(texte, langue, "ok", False, False)
        propose = echecs + 1 >= 2  # une relance, puis mode texte
        return TranscriptionResult("", langue, statut, propose, not propose)
