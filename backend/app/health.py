"""GET /api/health : état du Backend et présence (booléen) de la clé Mistral."""

import os

from fastapi import APIRouter

from app.db import describe_database, get_engine

router = APIRouter()


@router.get("/api/health")
def health() -> dict[str, object]:
    # Seul un booléen est exposé pour la clé ; pour la base, jamais le chemin complet.
    """Vérifie que le service répond. Indique si la clé Mistral est présente (sans la révéler) et quelle base est utilisée."""
    return {
        "status": "ok",
        "mistral_api_key_present": bool(os.environ.get("MISTRAL_API_KEY", "").strip()),
        "database": describe_database(get_engine()),
    }
