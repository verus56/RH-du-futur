"""Machine d'états du pré-entretien (exigences 11.3-11.5, 11.8-11.11, 11.18, 14.1, 14.3).

Automate pur et déterministe : aucun LLM, aucun réseau, aucune horloge, aucun aléa.
Les décisions de progression et de clôture ne dépendent que de l'état et des faits
portés par l'événement (`ReponseCandidat`). Les faits qui demandent une
interprétation (réponse ambiguë, insulte, question sur le salaire, demande d'humain)
sont déterminés en amont par l'orchestration et passés comme booléens.

`input_mode` (voice/text) est une métadonnée stockée avec la réponse ; il n'intervient
dans aucune branche de décision (exigence 11.18, Property 14).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Callable, Literal

MAX_ECHANGES = 15  # 6 questions fixes + 5 personnalisées + reformulations
MAX_INSULTES = 3
# 3 questions issues des zones d'ombre du CV + 2 questions issues des expériences du CV.
MAX_QUESTIONS_PERSONNALISEES = 5
NON_PRECISEE = "non précisée"

InputMode = Literal["voice", "text"]
MotifCloture = Literal["termine", "plafond_echanges", "insultes"]

# Questions fixes dans l'ordre de l'exigence 11.1.
QUESTIONS_FIXES: tuple[str, ...] = (
    "disponibilite",
    "mobilite",
    "pretentions_salariales",
    "permis_conduire",
    "horaires_decales",
    "niveau_anglais",
)

TEXTES_FIXES: dict[str, dict[str, str]] = {
    "fr": {
        "disponibilite": "Quand seriez-vous disponible pour prendre ce poste ?",
        "mobilite": "Êtes-vous mobile géographiquement ?",
        "pretentions_salariales": "Quelles sont vos prétentions salariales ?",
        "permis_conduire": "Avez-vous le permis de conduire ?",
        "horaires_decales": "Êtes-vous disponible pour travailler en horaires décalés ?",
        "niveau_anglais": "Quel est votre niveau d'anglais ?",
    },
    "en": {
        "disponibilite": "When would you be available to start?",
        "mobilite": "Are you geographically mobile?",
        "pretentions_salariales": "What are your salary expectations?",
        "permis_conduire": "Do you hold a driving licence?",
        "horaires_decales": "Are you available to work shifted hours?",
        "niveau_anglais": "What is your level of English?",
    },
}


@dataclass(frozen=True)
class Question:
    id: str
    type: Literal["fixe", "personnalisee"]
    texte: str  # texte prédéfini (fixe) ou texte généré (personnalisée)


@dataclass(frozen=True)
class ReponseCandidat:
    """Événement : un message du candidat (texte saisi ou transcription confirmée)."""

    message: str
    input_mode: InputMode = "text"  # métadonnée uniquement
    ambigue: bool = False  # ne répond pas à la question / ambigu
    insulte: bool = False
    question_salaire: bool = False  # le candidat pose une question sur le salaire (14.4)
    demande_humain: bool = False  # le candidat demande à parler à un humain (14.10)
    valeur_typee: Any = None  # valeur extraite (fourchette, booléen, CECRL...), 11.9


@dataclass(frozen=True)
class ReponseEnregistree:
    question_id: str
    question_type: Literal["fixe", "personnalisee"]
    texte: str
    precisee: bool  # False => « non précisée »
    valeur_typee: Any
    input_mode: InputMode  # métadonnée stockée


@dataclass(frozen=True)
class EtatEntretien:
    questions_fixes_restantes: tuple[Question, ...]
    questions_personnalisees_restantes: tuple[Question, ...]
    reponses: tuple[ReponseEnregistree, ...] = ()
    nb_echanges: int = 0
    nb_insultes: int = 0
    reformulation_faite: bool = False  # la question courante a déjà été reformulée
    nb_personnalisees_ecartees: int = 0
    demande_humain: bool = False
    question_salaire_posee: bool = False
    alerte_insultes: bool = False
    clos: bool = False
    motif_cloture: MotifCloture | None = None

    @property
    def index_courant(self) -> int:
        return len(self.reponses)


def etat_initial(
    questions_personnalisees: list[str] | tuple[str, ...] = (),
    *,
    est_sensible: Callable[[str], bool] | None = None,
    langue: str = "fr",
) -> EtatEntretien:
    """Construit l'état initial.

    Au plus 3 questions personnalisées sont retenues ; celles jugées sensibles sont
    abandonnées sans remplacement (11.10, 11.11). Les textes vides sont ignorés.
    """
    textes = TEXTES_FIXES.get(langue, TEXTES_FIXES["fr"])
    fixes = tuple(Question(qid, "fixe", textes[qid]) for qid in QUESTIONS_FIXES)
    candidates = [t for t in questions_personnalisees if t and t.strip()]
    candidates = candidates[:MAX_QUESTIONS_PERSONNALISEES]
    gardees: list[Question] = []
    for i, texte in enumerate(candidates, start=1):
        if est_sensible is not None and est_sensible(texte):
            continue
        gardees.append(Question(f"perso_{i}", "personnalisee", texte))
    return EtatEntretien(
        questions_fixes_restantes=fixes,
        questions_personnalisees_restantes=tuple(gardees),
        nb_personnalisees_ecartees=len(candidates) - len(gardees),
    )


def question_suivante(etat: EtatEntretien) -> Question | None:
    """Question courante à poser, ou None si l'entretien est terminé (11.4, 11.5)."""
    if etat.clos or etat.nb_echanges >= MAX_ECHANGES:
        return None
    if etat.questions_fixes_restantes:
        return etat.questions_fixes_restantes[0]
    if etat.questions_personnalisees_restantes:
        return etat.questions_personnalisees_restantes[0]
    return None


def _clore(etat: EtatEntretien, motif: MotifCloture) -> EtatEntretien:
    return replace(etat, clos=True, motif_cloture=motif)


def _verifie_cloture(etat: EtatEntretien) -> EtatEntretien:
    if etat.clos:
        return etat
    if etat.nb_echanges >= MAX_ECHANGES:
        return _clore(etat, "plafond_echanges")
    if question_suivante(etat) is None:
        return _clore(etat, "termine")
    return etat


def _retire_question_courante(etat: EtatEntretien) -> EtatEntretien:
    if etat.questions_fixes_restantes:
        return replace(etat, questions_fixes_restantes=etat.questions_fixes_restantes[1:])
    return replace(
        etat, questions_personnalisees_restantes=etat.questions_personnalisees_restantes[1:]
    )


def enregistre_reponse(etat: EtatEntretien, reponse: ReponseCandidat) -> EtatEntretien:
    """Applique un message du candidat et renvoie le nouvel état (l'ancien est inchangé)."""
    if etat.clos:
        return etat
    courante = question_suivante(etat)
    if courante is None:
        return _verifie_cloture(etat)

    # 14.1 : message vide ou blanc -> on redemande, sans avancer ni compter d'échange.
    if not reponse.message or not reponse.message.strip():
        return etat
    
    # Protection contre les doublons : si le message exact a déjà été enregistré pour
    # cette question, on retourne l'état sans doublon (race condition réseau/concurrent).
    if etat.reponses:
        derniere = etat.reponses[-1]
        if (derniere.question_id == courante.id and 
            derniere.texte == reponse.message.strip()):
            # Message dupliqué pour la même question -> ignorer
            return etat

    # Faits portés par le message, indépendants de la suite du traitement.
    nouvel = replace(
        etat,
        nb_echanges=etat.nb_echanges + 1,
        demande_humain=etat.demande_humain or reponse.demande_humain,
        question_salaire_posee=etat.question_salaire_posee or reponse.question_salaire,
    )

    # 14.3 : insulte -> la question est reposée ; clôture avec alerte au 3e message insultant.
    if reponse.insulte:
        nouvel = replace(nouvel, nb_insultes=nouvel.nb_insultes + 1)
        if nouvel.nb_insultes >= MAX_INSULTES:
            return _clore(replace(nouvel, alerte_insultes=True), "insultes")
        return _verifie_cloture(nouvel)

    # 11.8 : ambigu -> une reformulation, puis « non précisée » et question suivante.
    if reponse.ambigue and not nouvel.reformulation_faite:
        return _verifie_cloture(replace(nouvel, reformulation_faite=True))

    precisee = not reponse.ambigue
    enregistree = ReponseEnregistree(
        question_id=courante.id,
        question_type=courante.type,
        texte=reponse.message if precisee else NON_PRECISEE,
        precisee=precisee,
        valeur_typee=reponse.valeur_typee if precisee else None,
        input_mode=reponse.input_mode,
    )
    nouvel = replace(
        _retire_question_courante(nouvel),
        reponses=nouvel.reponses + (enregistree,),
        reformulation_faite=False,
    )
    return _verifie_cloture(nouvel)
