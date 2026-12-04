"""Client LLM : unique point d'appel à l'API Mistral (exigence 20.1).

Basé sur le client asynchrone du SDK officiel ``mistralai`` (v3 : ``mistralai.client.Mistral``).
Signatures utilisées (vérifiées dans le package installé) :

* ``client.chat.complete_async(model, messages, response_format, timeout_ms)``
* ``client.audio.transcriptions.complete_async(model, file, language, context_bias, timeout_ms)``
* ``client.audio.speech.complete_async(input, model, response_format, timeout_ms)``
  -> ``SpeechResponse.audio_data`` (base64).

La clé est lue uniquement depuis ``MISTRAL_API_KEY`` à chaque appel ; elle n'est ni journalisée
ni renvoyée. Les noms de modèles viennent de l'environnement (exigence 20.5).
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Protocol, runtime_checkable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT_S = 20.0
DEFAULT_TEXT_MODEL = "mistral-small-latest"  # valeur de repli ; surchargeable via MISTRAL_LLM_MODEL


# --------------------------------------------------------------------------- erreurs
class LLMError(Exception):
    """Base des erreurs du client LLM. Les messages ne contiennent jamais de secret."""


class LLMApiKeyMissingError(LLMError):
    """MISTRAL_API_KEY absente : levée sans aucun appel réseau (exigence 16.9)."""


class LLMUnavailableError(LLMError):
    """Échec réseau, timeout ou de schéma persistant après la relance unique."""


class AudioUnavailableError(LLMError):
    """Transcription indisponible (erreur ou timeout)."""


class TTSUnavailableError(LLMError):
    """Synthèse vocale indisponible (erreur ou timeout)."""


# --------------------------------------------------------------------------- types
@dataclass(frozen=True)
class Transcription:
    text: str
    language: str | None = None


@dataclass(frozen=True)
class AudioSynthese:
    audio: bytes
    format: str = "mp3"


@runtime_checkable
class LLMClient(Protocol):
    """Interface substituable (tests : rejouer des réponses enregistrées)."""

    async def complete_structured(
        self,
        prompt: str,
        json_schema: type[BaseModel] | dict[str, Any],
        model: str | None = None,
        timeout: float = DEFAULT_TIMEOUT_S,
    ) -> dict[str, Any]: ...

    async def transcribe(
        self,
        audio: bytes,
        model: str | None = None,
        langue: str | None = None,
        vocabulaire_contexte: list[str] | None = None,
        timeout: float = DEFAULT_TIMEOUT_S,
    ) -> Transcription: ...

    async def synthesize(
        self,
        texte: str,
        model: str | None = None,
        langue: str | None = None,
        timeout: float = DEFAULT_TIMEOUT_S,
    ) -> AudioSynthese: ...


def _api_key() -> str:
    key = os.environ.get("MISTRAL_API_KEY", "").strip()
    if not key:
        raise LLMApiKeyMissingError("MISTRAL_API_KEY n'est pas configurée.")
    return key


_DEFAULT_TTS_VOICES = {"fr": "voice_592", "en": "voice_485"}  # Marie (FR), Rob (EN-US)


def _tts_voice(langue: str | None) -> str:
    """Voix prédéfinie (obligatoire pour l'API TTS) ; surchargeable par MISTRAL_TTS_VOICE_FR/_EN."""
    lang = (langue or "fr").lower()[:2]
    lang = lang if lang in _DEFAULT_TTS_VOICES else "fr"
    return os.environ.get(f"MISTRAL_TTS_VOICE_{lang.upper()}", "").strip() or _DEFAULT_TTS_VOICES[lang]


def _model_from_env(explicit: str | None, env_name: str, default: str = "") -> str:
    model = explicit or os.environ.get(env_name, "").strip() or default
    if not model:
        raise LLMUnavailableError(f"Modèle non configuré ({env_name}).")
    return model


def _default_sdk_factory(api_key: str) -> Any:
    from mistralai.client import Mistral

    return Mistral(api_key=api_key)


class MistralLLMClient:
    """Implémentation réelle au-dessus du SDK asynchrone ``mistralai``."""

    def __init__(self, sdk_factory: Callable[[str], Any] = _default_sdk_factory) -> None:
        self._sdk_factory = sdk_factory

    # -- texte structuré ---------------------------------------------------
    async def complete_structured(
        self,
        prompt: str,
        json_schema: type[BaseModel] | dict[str, Any],
        model: str | None = None,
        timeout: float = DEFAULT_TIMEOUT_S,
    ) -> dict[str, Any]:
        key = _api_key()  # avant tout appel réseau
        model_name = _model_from_env(model, "MISTRAL_LLM_MODEL", DEFAULT_TEXT_MODEL)
        if isinstance(json_schema, dict):
            schema_dict, validator = json_schema, None
        else:
            schema_dict, validator = json_schema.model_json_schema(), json_schema
        response_format = {
            "type": "json_schema",
            "json_schema": {"name": "reponse", "schema": schema_dict, "strict": True},
        }
        sdk = self._sdk_factory(key)

        last_exc: BaseException | None = None
        for _attempt in range(2):  # un appel + une seule relance
            try:
                response = await asyncio.wait_for(
                    sdk.chat.complete_async(
                        model=model_name,
                        messages=[{"role": "user", "content": prompt}],
                        response_format=response_format,
                        timeout_ms=int(timeout * 1000),
                    ),
                    timeout=timeout,
                )
                content = response.choices[0].message.content
                if not isinstance(content, str):
                    raise ValueError("contenu non textuel")
                data = json.loads(content)
                if validator is not None:
                    return validator.model_validate(data).model_dump(mode="json")
                if not isinstance(data, dict):
                    raise ValueError("objet JSON attendu")
                return data
            except (ValidationError, ValueError, TypeError, IndexError, AttributeError) as exc:
                last_exc = exc  # échec de schéma
            except Exception as exc:  # réseau, timeout, erreur SDK
                last_exc = exc
            logger.warning("Échec appel LLM structuré (%s)", type(last_exc).__name__)
        raise LLMUnavailableError(
            f"LLM indisponible après relance ({type(last_exc).__name__})."
        )

    # -- audio -------------------------------------------------------------
    async def transcribe(
        self,
        audio: bytes,
        model: str | None = None,
        langue: str | None = None,
        vocabulaire_contexte: list[str] | None = None,
        timeout: float = DEFAULT_TIMEOUT_S,
    ) -> Transcription:
        key = _api_key()
        try:
            model_name = _model_from_env(model, "MISTRAL_STT_MODEL")
            sdk = self._sdk_factory(key)
            kwargs: dict[str, Any] = {
                "model": model_name,
                "file": {"file_name": "enregistrement", "content": audio},
                "timeout_ms": int(timeout * 1000),
            }
            if langue:
                kwargs["language"] = langue
            if vocabulaire_contexte:
                kwargs["context_bias"] = list(vocabulaire_contexte)
            resp = await asyncio.wait_for(
                sdk.audio.transcriptions.complete_async(**kwargs), timeout=timeout
            )
            return Transcription(text=resp.text, language=getattr(resp, "language", None))
        except Exception as exc:
            logger.warning("Échec transcription (%s)", type(exc).__name__)
            raise AudioUnavailableError("Transcription indisponible.") from None

    async def synthesize(
        self,
        texte: str,
        model: str | None = None,
        langue: str | None = None,  # l'API de synthèse n'expose pas de paramètre de langue
        timeout: float = DEFAULT_TIMEOUT_S,
    ) -> AudioSynthese:
        key = _api_key()
        try:
            model_name = _model_from_env(model, "MISTRAL_TTS_MODEL")
            sdk = self._sdk_factory(key)
            voice = _tts_voice(langue)
            extra: dict[str, Any] = {"voice_id": voice} if voice else {}
            resp = await asyncio.wait_for(
                sdk.audio.speech.complete_async(
                    input=texte,
                    model=model_name,
                    **extra,
                    response_format="mp3",
                    stream=False,
                    timeout_ms=int(timeout * 1000),
                ),
                timeout=timeout,
            )
            return AudioSynthese(audio=base64.b64decode(resp.audio_data), format="mp3")
        except Exception as exc:
            logger.warning("Échec synthèse vocale (%s)", type(exc).__name__)
            raise TTSUnavailableError("Synthèse vocale indisponible.") from None


class ReplayLLMClient:
    """Rejoue des réponses enregistrées, sans aucun appel réseau (tests).

    Chaque file contient des valeurs ou des exceptions (levées telles quelles).
    """

    def __init__(
        self,
        structured: list[Any] | None = None,
        transcriptions: list[Any] | None = None,
        syntheses: list[Any] | None = None,
    ) -> None:
        self._structured = list(structured or [])
        self._transcriptions = list(transcriptions or [])
        self._syntheses = list(syntheses or [])
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    @staticmethod
    def _next(queue: list[Any], err: LLMError) -> Any:
        if not queue:
            raise err
        item = queue.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    async def complete_structured(self, prompt, json_schema, model=None, timeout=DEFAULT_TIMEOUT_S):
        self.calls.append(("structured", (prompt,)))
        item = self._next(self._structured, LLMUnavailableError("Aucune réponse enregistrée."))
        if not isinstance(json_schema, dict):
            item = json_schema.model_validate(item).model_dump(mode="json")
        return item

    async def transcribe(self, audio, model=None, langue=None, vocabulaire_contexte=None,
                         timeout=DEFAULT_TIMEOUT_S):
        self.calls.append(("transcribe", (langue,)))
        item = self._next(self._transcriptions, AudioUnavailableError("Aucune transcription enregistrée."))
        return item if isinstance(item, Transcription) else Transcription(text=str(item))

    async def synthesize(self, texte, model=None, langue=None, timeout=DEFAULT_TIMEOUT_S):
        self.calls.append(("synthesize", (texte,)))
        item = self._next(self._syntheses, TTSUnavailableError("Aucune synthèse enregistrée."))
        return item if isinstance(item, AudioSynthese) else AudioSynthese(audio=bytes(item))


# --------------------------------------------------------------------------- intégration FastAPI
_default_client = MistralLLMClient()


def get_llm_client() -> LLMClient:
    """Dépendance FastAPI : remplacer via ``app.dependency_overrides[get_llm_client]``."""
    return _default_client


def register_llm_error_handlers(app: FastAPI) -> None:
    """Les routes dépendantes du LLM renvoient un 503 explicite (exigences 16.7, 16.9, 16.11)."""

    def make(code: str, message: str) -> Callable[[Request, Exception], Awaitable[JSONResponse]]:
        async def handler(_request: Request, _exc: Exception) -> JSONResponse:
            return JSONResponse(status_code=503, content={"detail": message, "code": code})

        return handler

    app.add_exception_handler(
        LLMApiKeyMissingError,
        make("llm_api_key_missing", "Fonction indisponible : la clé API Mistral n'est pas configurée."),
    )
    app.add_exception_handler(
        LLMUnavailableError, make("llm_unavailable", "Le service LLM est temporairement indisponible.")
    )
    app.add_exception_handler(
        AudioUnavailableError, make("audio_unavailable", "Transcription indisponible : utilisez le mode texte.")
    )
    app.add_exception_handler(
        TTSUnavailableError, make("tts_unavailable", "Synthèse vocale indisponible : lecture en texte seul.")
    )
