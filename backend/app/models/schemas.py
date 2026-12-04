"""Modèles Pydantic purs (stockés en JSON dans les tables, ou échangés avec le LLM)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.enums import StatutCritere
from app.models.schema_strict import SchemaStrictMixin


def _now() -> datetime:
    return datetime.now(timezone.utc)


class ItemAvecCitation(BaseModel):
    valeur: str
    citation: str


class InterruptionCarriere(BaseModel):
    """Donnée neutre : aucune interprétation (exigence 3.x)."""

    duree_mois: int | None = None
    citation: str


class ExperienceProfil(BaseModel):
    poste: str
    duree_mois: int
    taille_equipe: int | None = None  # None => encadrement sans taille connue
    est_encadrement_hierarchique: bool
    citation: str


class ProfilStructure(SchemaStrictMixin):
    experiences: list[ExperienceProfil] = Field(default_factory=list)
    outils: list[ItemAvecCitation] = Field(default_factory=list)
    langues: list[ItemAvecCitation] = Field(default_factory=list)
    certifications: list[ItemAvecCitation] = Field(default_factory=list)
    formation: ItemAvecCitation | None = None
    interruption_carriere: InterruptionCarriere | None = None


class StatutCritereResultat(BaseModel):
    critere_id: UUID
    statut: StatutCritere
    source: Literal["calcule", "llm"]
    citation: str | None = None
    explication: str | None = None


class VerdictResult(BaseModel):
    verdict: Literal["a_rencontrer", "a_examiner", "non_retenu"]
    motif_principal: str
    regles_appliquees: list[str] = Field(default_factory=list)
    calcule_le: datetime = Field(default_factory=_now)


class Alerte(BaseModel):
    type: str  # ex. "injection", "citation_rejetee", "extraction_echec", "insulte"
    message: str
    extrait: str | None = None
    horodatage: datetime = Field(default_factory=_now)


class ReponseStructuree(BaseModel):
    question_id: str
    type: Literal["fixe", "personnalisee"]
    valeur: str | int | bool | None = None
    champ_type: Literal[
        "texte", "fourchette_salariale", "booleen", "niveau_cecrl", "non_precisee"
    ]
    citation: str
    input_mode: Literal["voice", "text"]  # sans effet sur le traitement (Property 14)


class PointFort(BaseModel):
    texte: str
    source: Literal["cv", "entretien"]
    citation: str  # vérifiée par code contre le texte source


class CompetenceManquante(BaseModel):
    critere_id: UUID
    critere_libelle: str
    explication: str


class AnalyseReponse(BaseModel):
    question_id: str
    question: str
    resume: str
    adequation: Literal["adequate", "partielle", "insuffisante", "non_precisee"]
    vigilance: str | None = None
    citation: str | None = None


class ReferenceElement(BaseModel):
    type: Literal["point_fort", "competence_manquante", "analyse_reponse"]
    index: int


class Recommandation(BaseModel):
    valeur: Literal["accepter", "refuser", "approfondir"]
    argumentaire: str
    references: list[ReferenceElement] = Field(default_factory=list)


class EvaluationContenu(SchemaStrictMixin):
    """Contenu de l'Évaluation_Finale (aide à la décision, distinct du Verdict)."""

    score_global: int = Field(ge=0, le=100)
    niveau_confiance: Literal["faible", "moyen", "eleve"]
    points_forts: list[PointFort] = Field(default_factory=list)
    competences_manquantes: list[CompetenceManquante] = Field(default_factory=list)
    analyse_reponses: list[AnalyseReponse] = Field(default_factory=list)
    recommandation: Recommandation
    limites: list[str] = Field(default_factory=list)
    # Champs renseignés par le code après la post-validation (jamais demandés au LLM : absents du schéma)
    avertissements: list[str] = Field(default_factory=list)  # éléments écartés, dédoublonnés
    nb_elements_ecartes: int = Field(default=0, ge=0)

    @classmethod
    def model_json_schema(cls, *args: Any, **kwargs: Any) -> dict[str, Any]:  # type: ignore[override]
        schema = super().model_json_schema(*args, **kwargs)
        for nom in CHAMPS_CALCULES:
            schema["properties"].pop(nom, None)
        schema["required"] = [r for r in schema.get("required", []) if r not in CHAMPS_CALCULES]
        return schema


CHAMPS_CALCULES = ("avertissements", "nb_elements_ecartes")


class AudioConfig(BaseModel):
    """Lu depuis l'environnement au démarrage, jamais codé en dur (exigence 20.5)."""

    mistral_stt_model: str = "voxtral-mini-transcribe-3-0"  # MISTRAL_STT_MODEL
    mistral_tts_model: str = "voxtral-mini-tts-3-0"  # MISTRAL_TTS_MODEL
    max_recording_seconds: int = 60
    max_recording_bytes: int = 5 * 1024 * 1024
    stt_tts_timeout_seconds: int = 20
