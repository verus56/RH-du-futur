"""Service de synthèse vocale (exigences 11.12, 11.13, 12.7, 14.17, 14.19, 16.11).

* Le texte synthétisé est exactement le texte affiché en sous-titres (jamais modifié).
* Cache mémoire ``(langue, question_id)`` réservé aux Questions_Fixes ; jamais pour les
  questions personnalisées ni les messages de clôture.
* Single-flight : des demandes concurrentes pour la même clé ne synthétisent qu'une fois.
* Erreur ou délai (> 20 s) => ``TTSUnavailableError``. Ne doit jamais être appelé en Mode_Texte.
"""

from __future__ import annotations

import asyncio
import logging

from app.config import load_settings
from app.services.llm_client import AudioSynthese, LLMClient, TTSUnavailableError

logger = logging.getLogger(__name__)

TTS_TIMEOUT_S = 20.0
AUDIO_MEDIA_TYPES = {"mp3": "audio/mpeg", "wav": "audio/wav", "opus": "audio/ogg", "flac": "audio/flac"}

CleCache = tuple[str, str]  # (langue, question_id)


def media_type(synthese: AudioSynthese) -> str:
    """Type MIME à renvoyer au navigateur (mp3 par défaut, cf. llm_client)."""
    return AUDIO_MEDIA_TYPES.get(synthese.format, "application/octet-stream")


class TTSService:
    def __init__(
        self,
        client: LLMClient,
        model: str | None = None,
        timeout: float = TTS_TIMEOUT_S,
    ) -> None:
        self._client = client
        self._model = model
        self._timeout = timeout
        self._cache: dict[CleCache, tuple[str, AudioSynthese]] = {}
        self._en_cours: dict[CleCache, asyncio.Task[AudioSynthese]] = {}

    # ------------------------------------------------------------------ API
    async def synthetiser(
        self, texte: str, langue: str, texte_affiche: str | None = None
    ) -> AudioSynthese:
        """Synthèse sans cache. ``texte_affiche`` (sous-titres) doit être identique à ``texte``."""
        self._verifier_texte(texte, texte_affiche)
        return await self._appeler(texte, langue)

    async def audio_pour_texte(
        self, texte: str, langue: str, texte_affiche: str | None = None
    ) -> AudioSynthese:
        """Questions personnalisées et messages de clôture : jamais de cache."""
        return await self.synthetiser(texte, langue, texte_affiche)

    async def audio_pour_question(
        self,
        question_id: str,
        texte: str,
        langue: str,
        fixe: bool,
        texte_affiche: str | None = None,
    ) -> AudioSynthese:
        self._verifier_texte(texte, texte_affiche)
        if not fixe:
            return await self._appeler(texte, langue)

        cle: CleCache = (langue, question_id)
        entree = self._cache.get(cle)
        if entree is not None and entree[0] == texte:
            return entree[1]

        tache = self._en_cours.get(cle)
        if tache is None:
            tache = asyncio.ensure_future(self._remplir(cle, texte, langue))
            self._en_cours[cle] = tache
        # shield : l'annulation d'un appelant n'annule pas la synthèse partagée
        return await asyncio.shield(tache)

    def vider_cache(self) -> None:
        self._cache.clear()

    @staticmethod
    def type_mime(synthese: AudioSynthese) -> str:
        return media_type(synthese)

    # ------------------------------------------------------------ internes
    @staticmethod
    def _verifier_texte(texte: str, texte_affiche: str | None) -> None:
        if not isinstance(texte, str) or not texte.strip():
            raise ValueError("Texte à synthétiser vide.")
        if texte_affiche is not None and texte_affiche != texte:
            raise ValueError("Le texte synthétisé doit être identique au texte des sous-titres.")

    async def _remplir(self, cle: CleCache, texte: str, langue: str) -> AudioSynthese:
        try:
            synthese = await self._appeler(texte, langue)
            self._cache[cle] = (texte, synthese)
            return synthese
        finally:
            self._en_cours.pop(cle, None)

    async def _appeler(self, texte: str, langue: str) -> AudioSynthese:
        model = self._model or load_settings().mistral_tts_model or None
        try:
            return await asyncio.wait_for(
                self._client.synthesize(
                    texte, model=model, langue=langue, timeout=self._timeout
                ),
                timeout=self._timeout,
            )
        except TTSUnavailableError:
            raise
        except Exception as exc:  # timeout ou erreur inattendue
            logger.warning("Échec TTS (%s)", type(exc).__name__)
            raise TTSUnavailableError("Synthèse vocale indisponible.") from None
