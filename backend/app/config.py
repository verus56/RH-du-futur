"""Configuration lue exclusivement depuis les variables d'environnement.

Aucun nom de modèle n'est codé en dur : les valeurs par défaut documentées
(`MISTRAL_STT_MODEL`, `MISTRAL_TTS_MODEL`, ...) vivent dans `.env.example`.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path


def load_dotenv_file(paths: list[Path] | None = None) -> list[str]:
    """Charge ``./.env`` ou ``../.env`` (exécution locale) sans écraser l'environnement existant.

    Chargeur minimal (KEY=VALUE, commentaires ``#``, guillemets simples ou doubles) :
    python-dotenv n'est pas une dépendance autorisée (exigence 20.6). Sous Docker, les
    variables viennent de docker compose et le fichier est absent : aucun effet.
    Retourne les noms de variables définies (jamais les valeurs).
    """
    candidates = paths if paths is not None else [Path(".env"), Path("..") / ".env"]
    for path in candidates:
        try:
            if not path.is_file():
                continue
            lines = path.read_text(encoding="utf-8-sig").splitlines()
        except OSError:
            continue
        loaded: list[str] = []
        for raw in lines:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line[7:].lstrip()
            name, _, value = line.partition("=")
            name, value = name.strip(), value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            if name and name not in os.environ:
                os.environ[name] = value
                loaded.append(name)
        return loaded  # premier fichier trouvé uniquement
    return []


# Les tests ne doivent jamais dépendre d'un .env local (ni utiliser la vraie clé).
if "pytest" not in sys.modules:
    load_dotenv_file()


def _env(name: str, default: str = "") -> str:
    value = os.environ.get(name)
    return default if value is None else value.strip()


def _env_bool(name: str, default: bool = False) -> bool:
    raw = _env(name)
    if not raw:
        return default
    return raw.lower() in {"1", "true", "yes", "on"}


def _env_list(name: str) -> list[str]:
    return [item.strip() for item in _env(name).split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    mistral_api_key: str
    mistral_llm_model: str
    mistral_eval_model: str
    mistral_stt_model: str
    mistral_tts_model: str
    database_url: str
    cors_origins: list[str]

    @property
    def llm_available(self) -> bool:
        return bool(self.mistral_api_key)


def load_settings() -> Settings:
    """Lit l'environnement à chaque appel (pratique pour les tests)."""
    return Settings(
        mistral_api_key=_env("MISTRAL_API_KEY"),
        mistral_llm_model=_env("MISTRAL_LLM_MODEL", "mistral-small-latest"),
        # Évaluation_Finale : modèle dédié ; à défaut, le modèle texte courant.
        mistral_eval_model=_env("MISTRAL_EVAL_MODEL") or _env("MISTRAL_LLM_MODEL", "mistral-small-latest"),
        mistral_stt_model=_env("MISTRAL_STT_MODEL"),
        mistral_tts_model=_env("MISTRAL_TTS_MODEL"),
        database_url=_env("DATABASE_URL"),
        cors_origins=_env_list("CORS_ORIGINS"),
    )
