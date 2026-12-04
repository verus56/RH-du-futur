"""Placement Kanban et transitions (exigences 21 et 22, design section 15).

Module PUR : aucun accès base, réseau ou LLM. Il est la seule source de vérité du placement
d'un Candidat dans une colonne et de la table des transitions. Les fonctions ne mutent jamais
leur entrée : une transition renvoie un nouvel ``EtatKanban`` ou lève ``TransitionInterdite``
(code ``transition_interdite``, HTTP 409).

Ambiguïtés levées
-----------------
* « Traitement terminé » pour ``selectionner_entretien`` : le design écrit ``≠ en_cours``. On
  suit le design : ``termine``, ``a_traiter_manuellement`` et ``erreur`` sont acceptés (tout
  Verdict, y compris sans Verdict, est sélectionnable, 22.2) ; seul ``en_cours`` est refusé.
* ``refuser`` n'est autorisé que depuis la colonne ``tri`` (CV non sélectionné) ou depuis la
  colonne ``decision`` ; jamais depuis ``entretien`` (22.12). ``accepter`` exige la colonne
  ``decision`` ET un entretien clos (22.12, pas de placement avant clôture). Les deux exigent
  qu'aucune Décision_Finale ne soit active.
* ``cloturer_entretien`` (automatique, 22.4) est permis depuis ``entretien`` et depuis ``tri``
  (lien déjà utilisé puis retiré, design). Il est idempotent si l'entretien est déjà clos
  (23.2) : l'état est renvoyé inchangé. Il n'efface pas une Décision_Finale existante.
* ``retirer_selection`` : refusé si l'entretien est clos. Si l'entretien est ``en_cours``
  (démarré), ``confirmer=True`` est obligatoire, sinon ``TransitionInterdite`` avec le code
  ``confirmation_requise`` (design : 409 ``confirmation_requise``).
* ``annuler_decision`` : l'état résultant n'a plus de Décision_Finale ; la colonne se
  déduit de ``colonne_de`` (``decision`` si entretien clos, sinon ``tri`` ou ``entretien``
  selon ``selection_entretien_le``, qui vaut ``None`` après un refus depuis la colonne tri).
* Placement : ``colonne_de`` suit l'ordre du design (clôture, puis décision, puis sélection).
  Les états incohérents (ex. décision sans clôture mais avec sélection) sont donc placés dans
  ``decision`` : la fonction est totale et renvoie toujours exactement une colonne.
* Sous-groupes : colonne ``tri`` -> verdict, ou ``sans_verdict`` si absent ou si le traitement
  est ``en_cours``; colonne ``decision`` -> ``sans_decision`` (placé en tête, 21.9), ``acceptes``
  ou ``refuses`` ; colonne ``entretien`` -> ``None``.
* ``statut_evaluation_attendu`` : un refus direct (décision ``refuser`` sans clôture) donne
  ``non_applicable`` (22.6), calculé et non stocké.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from typing import Literal

Colonne = Literal["tri", "entretien", "decision"]
Verdict = Literal["a_rencontrer", "a_examiner", "non_retenu"]
EtatTraitement = Literal["en_cours", "termine", "a_traiter_manuellement", "erreur"]
TypeDecision = Literal["accepter", "refuser"]
Action = Literal[
    "selectionner_entretien",
    "retirer_selection",
    "cloturer_entretien",
    "refuser",
    "accepter",
    "annuler_decision",
]

COLONNES: tuple[Colonne, ...] = ("tri", "entretien", "decision")
ACTIONS: tuple[str, ...] = (
    "selectionner_entretien",
    "retirer_selection",
    "cloturer_entretien",
    "refuser",
    "accepter",
    "annuler_decision",
)

CODE_TRANSITION_INTERDITE = "transition_interdite"
CODE_CONFIRMATION_REQUISE = "confirmation_requise"


class TransitionInterdite(Exception):
    """Transition absente de la table (exigence 22.12). Code stable pour la couche HTTP (409)."""

    def __init__(self, action: str, colonne: str, message: str, code: str = CODE_TRANSITION_INTERDITE):
        super().__init__(message)
        self.action = action
        self.colonne = colonne
        self.code = code
        self.message = message


@dataclass(frozen=True)
class EtatKanban:
    """État persisté minimal dont dépend le placement."""

    verdict: Verdict | None = None
    etat_traitement: EtatTraitement = "en_cours"
    selection_entretien_le: datetime | None = None
    entretien_termine_le: datetime | None = None
    decision_finale: TypeDecision | None = None
    entretien_demarre: bool = False  # au moins un échange : état « en_cours » du Pré-entretien
    motif_cloture: str | None = None


def colonne_de(etat: EtatKanban) -> Colonne:
    if etat.entretien_termine_le is not None:
        return "decision"
    if etat.decision_finale is not None:
        return "decision"
    if etat.selection_entretien_le is not None:
        return "entretien"
    return "tri"


def sous_groupe_de(etat: EtatKanban) -> str | None:
    colonne = colonne_de(etat)
    if colonne == "tri":
        if etat.etat_traitement == "en_cours" or etat.verdict is None:
            return "sans_verdict"
        return etat.verdict
    if colonne == "decision":
        if etat.decision_finale == "accepter":
            return "acceptes"
        if etat.decision_finale == "refuser":
            return "refuses"
        return "sans_decision"
    return None


def statut_evaluation_attendu(etat: EtatKanban) -> str | None:
    """``non_applicable`` pour un refus depuis la colonne tri ; sinon ``None`` (lu en base)."""
    if etat.decision_finale == "refuser" and etat.entretien_termine_le is None:
        return "non_applicable"
    return None


def _interdit(action: str, etat: EtatKanban, raison: str, code: str = CODE_TRANSITION_INTERDITE):
    col = colonne_de(etat)
    return TransitionInterdite(action, col, f"Transition « {action} » interdite depuis « {col} » : {raison}.", code)


def transition(
    etat: EtatKanban,
    action: str,
    *,
    maintenant: datetime | None = None,
    confirmer: bool = False,
    motif_cloture: str | None = None,
) -> EtatKanban:
    """Applique ``action`` ou lève ``TransitionInterdite``. ``maintenant`` est injecté (pureté)."""
    if action not in ACTIONS:
        raise _interdit(action, etat, "action inconnue")
    col = colonne_de(etat)
    clos = etat.entretien_termine_le is not None

    if action == "selectionner_entretien":
        if col != "tri":
            raise _interdit(action, etat, "réservée à la colonne tri")
        if etat.etat_traitement == "en_cours":
            raise _interdit(action, etat, "CV en cours de traitement")
        return replace(etat, selection_entretien_le=_now(maintenant, action, etat))

    if action == "retirer_selection":
        if col != "entretien" or clos:
            raise _interdit(action, etat, "réservée à la colonne entretien non clôturée")
        if etat.entretien_demarre and not confirmer:
            raise _interdit(
                action, etat, "confirmation requise : le Pré-entretien est en cours", CODE_CONFIRMATION_REQUISE
            )
        return replace(etat, selection_entretien_le=None, entretien_demarre=False)

    if action == "cloturer_entretien":
        if clos:
            return etat  # idempotence (23.2)
        return replace(etat, entretien_termine_le=_now(maintenant, action, etat), motif_cloture=motif_cloture)

    if action == "refuser":
        if col not in ("tri", "decision"):
            raise _interdit(action, etat, "impossible depuis la colonne entretien")
        if etat.decision_finale is not None:
            raise _interdit(action, etat, "une décision finale est déjà active")
        return replace(etat, decision_finale="refuser")

    if action == "accepter":
        if col != "decision" or not clos:
            raise _interdit(action, etat, "exige un Pré-entretien clôturé en colonne decision")
        if etat.decision_finale is not None:
            raise _interdit(action, etat, "une décision finale est déjà active")
        return replace(etat, decision_finale="accepter")

    # annuler_decision
    if col != "decision" or etat.decision_finale is None:
        raise _interdit(action, etat, "aucune décision finale active")
    return replace(etat, decision_finale=None)


def _now(maintenant: datetime | None, action: str, etat: EtatKanban) -> datetime:
    if maintenant is None:
        raise ValueError("'maintenant' est requis (fonction pure, pas d'horloge implicite)")
    return maintenant
