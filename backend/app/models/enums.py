from __future__ import annotations

from enum import Enum


class NiveauCritere(str, Enum):
    ELIMINATOIRE = "eliminatoire"
    IMPORTANT = "important"
    APPRECIE = "apprecie"


class CodeCritere(str, Enum):
    """Code machine optionnel d'un critère (routage de l'évaluation, tâche 5.5)."""

    MANAGEMENT = "management"
    WMS = "wms"
    SECURITE = "securite"
    ANGLAIS = "anglais"
    FRANCAIS = "francais"
    DISPONIBILITE = "disponibilite"
    FORMATION = "formation"
    AUTRE = "autre"


class StatutCritere(str, Enum):
    REMPLI = "rempli"
    PARTIEL = "partiel"
    NON_REMPLI = "non_rempli"
    INCONNU = "inconnu"
