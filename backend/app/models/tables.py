"""Tables SQLModel. Les champs imbriqués sont stockés en JSON.

Aucune colonne ni chemin audio : seule la transcription texte est persistée
(exigences 11.19, 15.9).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, TypeAdapter
from sqlalchemy import JSON, Column, String, Text
from sqlalchemy.types import TypeDecorator
from sqlmodel import Field, SQLModel

from app.models.enums import CodeCritere, NiveauCritere
from app.models.schemas import (
    Alerte,
    EvaluationContenu,
    ProfilStructure,
    ReponseStructuree,
    StatutCritereResultat,
    VerdictResult,
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


class PydanticJSON(TypeDecorator):
    """Colonne JSON (de)sérialisée via un TypeAdapter Pydantic (modèle, liste, ou None)."""

    impl = JSON
    cache_ok = True

    def __init__(self, annotation: Any):
        super().__init__()
        self._adapter = TypeAdapter(annotation)
        self._annotation = annotation

    def process_bind_param(self, value: Any, dialect: Any) -> Any:
        if value is None:
            return None
        return self._adapter.dump_python(value, mode="json")

    def process_result_value(self, value: Any, dialect: Any) -> Any:
        if value is None:
            return None
        return self._adapter.validate_python(value)


def _json_col(annotation: Any, default_none: bool = False) -> Column:
    return Column(PydanticJSON(annotation), nullable=default_none)


class Offre(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    texte_annonce: str = Field(default="", sa_column=Column(Text, nullable=False))
    titre: str | None = None
    # Référence métier de l'annonce (ex. ORV-LOG-2611) : clé naturelle du Script_Seed
    reference: str | None = Field(default=None, index=True)
    cree_le: datetime = Field(default_factory=_now)
    # Critères validés par le recruteur = référence de l'offre (exigence 1.3)
    criteres_valides: bool = False
    criteres_valides_le: datetime | None = None


class Critere(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    offre_id: UUID = Field(foreign_key="offre.id", index=True)
    libelle: str
    niveau: NiveauCritere
    description: str = ""
    # Code machine optionnel (tâche 5.5) : routage management/français/formation
    code: CodeCritere | None = Field(
        default=None, sa_column=_json_col(CodeCritere | None, True)
    )


class Candidat(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    offre_id: UUID = Field(foreign_key="offre.id", index=True)
    texte_original: str = Field(default="", sa_column=Column(Text, nullable=False))
    texte_anonymise: str = Field(default="", sa_column=Column(Text, nullable=False))
    # Conservé tel quel ; ``etat_traitement`` est l'état détaillé du pipeline
    statut_traitement: Literal["en_cours", "ok", "a_traiter_manuellement"] = Field(
        default="en_cours", sa_column=Column(String, nullable=False)
    )
    # Pipeline de traitement (tâche 5.6) : état affiché par le tableau de bord
    etat_traitement: Literal[
        "en_cours", "termine", "a_traiter_manuellement", "erreur"
    ] = Field(default="en_cours", sa_column=Column(String, nullable=False, default="en_cours"))
    nom_fichier: str | None = None
    # Nom du candidat lu dans l'en-tête du CV (affichage recruteur uniquement, jamais envoyé au LLM)
    nom_affiche: str | None = None
    # SHA-256 du fichier déposé (clé naturelle d'idempotence du Script_Seed)
    empreinte_fichier: str | None = Field(default=None, index=True)
    # Date de dépôt du CV (alerte « réponse en retard » après 7 jours, exigence 9.6)
    depose_le: datetime = Field(default_factory=_now)
    traite_le: datetime | None = None
    profil_structure: ProfilStructure | None = Field(
        default=None, sa_column=_json_col(ProfilStructure | None, True)
    )
    statuts_criteres: list[StatutCritereResultat] = Field(
        default_factory=list, sa_column=_json_col(list[StatutCritereResultat])
    )
    verdict: VerdictResult | None = Field(
        default=None, sa_column=_json_col(VerdictResult | None, True)
    )
    alertes: list[Alerte] = Field(
        default_factory=list, sa_column=_json_col(list[Alerte])
    )
    token_entretien: str | None = Field(default=None, index=True)
    token_expire_le: datetime | None = None
    # Voix (exigence 15.8) : consentement enregistré avant tout Enregistrement
    voice_consent: bool | None = None
    langue_entretien: Literal["fr", "en"] | None = Field(
        default=None, sa_column=Column(String, nullable=True)
    )
    # Pré-entretien (tâche 9.3) : état sérialisé de la Machine_États (reprise, exigence 10.3)
    # et Réponses_Structurées typées (exigences 11.6, 11.9). Aucune donnée audio.
    etat_entretien: dict | None = Field(default=None, sa_column=Column(JSON, nullable=True))
    reponses_structurees: list[ReponseStructuree] = Field(
        default_factory=list, sa_column=_json_col(list[ReponseStructuree])
    )
    # Tableau_Kanban (exigences 21, 22) : la colonne est calculée, jamais stockée
    selection_entretien_le: datetime | None = None
    entretien_termine_le: datetime | None = None
    # Décision finale du Recruteur (exigence 25) et Message_Candidat final associé
    decision_finale: Literal["accepter", "refuser"] | None = Field(
        default=None, sa_column=Column(String, nullable=True)
    )
    decision_finale_le: datetime | None = None
    decision_finale_message_id: UUID | None = None


class EchangeEntretien(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    candidat_id: UUID = Field(foreign_key="candidat.id", index=True)
    question_id: str
    transcript: str = Field(sa_column=Column(Text, nullable=False))  # texte uniquement
    input_mode: Literal["voice", "text"] = Field(sa_column=Column(String, nullable=False))
    langue_detectee: str | None = None
    horodatage: datetime = Field(default_factory=_now)


class JournalTour(SQLModel, table=True):
    """Journal de diagnostic d'un tour d'entretien : réponse reçue, analyse du LLM et message renvoyé.

    Permet de comprendre pourquoi une question est reposée (réponse jugée ambiguë, hors sujet, ou
    analyse indisponible). Contient la même réponse que EchangeEntretien, sans donnée supplémentaire.
    """

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    candidat_id: UUID = Field(foreign_key="candidat.id", index=True)
    horodatage: datetime = Field(default_factory=_now)
    question_id: str
    input_mode: str
    reponse: str = Field(sa_column=Column(Text, nullable=False))
    analyse_disponible: bool  # False si l'appel LLM d'analyse a échoué (aucun drapeau fiable)
    est_ambigu: bool
    est_hors_sujet: bool
    est_insulte: bool
    demande_humain: bool
    non_reponse: bool  # la réponse a été traitée comme ne répondant pas à la question
    reformulation: bool  # la question a été reposée (première non-réponse)
    message_renvoye: str | None = Field(default=None, sa_column=Column(Text, nullable=True))


class ActionRecruteur(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    candidat_id: UUID = Field(foreign_key="candidat.id", index=True)
    type: Literal[
        "inviter",
        "refuser",
        "attente",
        "selection_entretien",
        "retrait_selection",
        "decision_finale",
        "annulation_decision",
    ] = Field(sa_column=Column(String, nullable=False))
    date: datetime = Field(default_factory=_now)


class MessageCandidat(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    candidat_id: UUID = Field(foreign_key="candidat.id", index=True)
    contenu: str = Field(sa_column=Column(Text, nullable=False))
    statut: Literal["brouillon", "en_attente", "envoyé (simulé)"] = Field(
        default="brouillon", sa_column=Column(String, nullable=False)
    )
    date_envoi: datetime | None = None
    # Brouillon de Décision_Finale : type de décision enregistrée à la confirmation d'envoi
    # « inviter » : mail d'invitation au pré-entretien (sélection pour entretien), envoyé sans décision
    type_decision: Literal["accepter", "refuser", "inviter"] | None = Field(
        default=None, sa_column=Column(String, nullable=True)
    )


class Evaluation(SQLModel, table=True):
    """Évaluation_Finale courante d'un Pré-entretien (aide à la décision, jamais le Verdict).

    ``candidat_id`` est UNIQUE : au plus une ligne par Candidat, ce qui rend la création
    idempotente (exigence 23.2). Aucune clé étrangère vers le Verdict ni les Statuts_Critères.
    """

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    candidat_id: UUID = Field(foreign_key="candidat.id", unique=True, index=True)
    # Valeurs persistées en ASCII (sans accent) ; lecture tolérante des anciennes valeurs accentuées.
    statut: Literal["en_cours", "termine", "echec", "non_applicable"] = Field(
        default="en_cours", sa_column=Column(String, nullable=False, default="en_cours")
    )
    contenu: EvaluationContenu | None = Field(
        default=None, sa_column=_json_col(EvaluationContenu | None, True)
    )
    # Contenu précédent conservé pendant une relance
    version_precedente: EvaluationContenu | None = Field(
        default=None, sa_column=_json_col(EvaluationContenu | None, True)
    )
    modele: str | None = None
    calculee_le: datetime | None = None
    motif_echec: str | None = None
    demarree_le: datetime | None = None
