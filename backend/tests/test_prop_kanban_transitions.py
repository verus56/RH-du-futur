# Feature: rh-du-futur-recrutement, Property 21: Machine d'états des transitions
"""Property 21 : machine d'états des transitions Kanban.

**Validates: Requirements 22.1, 22.5, 22.6, 22.7, 22.8, 22.9, 22.12**

Séquences aléatoires d'actions appliquées à ``kanban.transition`` depuis des états initiaux
valides, comparées à un oracle indépendant écrit ici à partir de l'exigence 22.
"""

from datetime import datetime, timezone

from hypothesis import HealthCheck, given, settings, strategies as st

from app import kanban
from app.kanban import EtatKanban, TransitionInterdite, colonne_de, transition

NOW = datetime(2026, 1, 10, 12, 0, tzinfo=timezone.utc)
ACTIONS = [
    "selectionner_entretien",
    "retirer_selection",
    "cloturer_entretien",
    "refuser",
    "accepter",
    "annuler_decision",
]


# --------------------------------------------------------------------------- oracle (exigence 22)
# Modèle : (selectionne, demarre, clos, decision, traitement) ; la colonne est déduite
# de la règle 22.10 : clôturé ou décidé -> decision ; sinon sélectionné -> entretien ; sinon tri.
def oracle_colonne(sel, clos, dec):
    if clos or dec:
        return "decision"
    return "entretien" if sel else "tri"


def oracle_step(m, action, confirmer):
    """Renvoie (nouveau_modèle, None) ou (None, code_erreur)."""
    sel, demarre, clos, dec, trait = m
    col = oracle_colonne(sel, clos, dec)
    if action == "selectionner_entretien":  # 22.1, 22.2
        if col == "tri" and trait != "en_cours":
            return (True, demarre, clos, dec, trait), None
        return None, "transition_interdite"
    if action == "retirer_selection":  # 22.7, 22.8
        if col != "entretien" or clos:
            return None, "transition_interdite"
        if demarre and not confirmer:
            return None, "confirmation_requise"
        return (False, False, clos, dec, trait), None
    if action == "cloturer_entretien":  # 22.4 (idempotent)
        return (sel, demarre, True, dec, trait), None
    if action == "refuser":  # 22.5, 22.6 : depuis tri, ou depuis decision (clôturé)
        if col in ("tri", "decision") and dec is None:
            return (sel, demarre, clos, "refuser", trait), None
        return None, "transition_interdite"
    if action == "accepter":  # 22.12 : jamais avant clôture
        if col == "decision" and clos and dec is None:
            return (sel, demarre, clos, "accepter", trait), None
        return None, "transition_interdite"
    if action == "annuler_decision":  # 22.9
        if col == "decision" and dec is not None:
            return (sel, demarre, clos, None, trait), None
        return None, "transition_interdite"
    raise AssertionError(action)


def to_model(e: EtatKanban):
    return (
        e.selection_entretien_le is not None,
        e.entretien_demarre,
        e.entretien_termine_le is not None,
        e.decision_finale,
        e.etat_traitement,
    )


# --------------------------------------------------------------------------- stratégies
@st.composite
def etats_initiaux(draw):
    """États valides : tri, entretien (démarré ou non), ou decision (clos, avec/sans décision),
    ou refus direct depuis tri."""
    kind = draw(st.sampled_from(["tri", "entretien", "decision_clos", "refus_direct", "clos_retire"]))
    trait = draw(st.sampled_from(["termine", "a_traiter_manuellement", "erreur", "en_cours"]))
    if trait == "en_cours":
        verdict = None
    else:
        verdict = draw(st.sampled_from([None, "a_rencontrer", "a_examiner", "non_retenu"]))
    base = dict(verdict=verdict, etat_traitement=trait)
    if kind == "tri":
        return EtatKanban(**base)
    if trait == "en_cours":
        return EtatKanban(**base)
    if kind == "entretien":
        return EtatKanban(**base, selection_entretien_le=NOW, entretien_demarre=draw(st.booleans()))
    if kind == "refus_direct":
        return EtatKanban(**base, decision_finale="refuser")
    sel = NOW if kind == "decision_clos" else None
    return EtatKanban(
        **base,
        selection_entretien_le=sel,
        entretien_termine_le=NOW,
        decision_finale=draw(st.sampled_from([None, "accepter", "refuser"])),
    )


sequences = st.lists(st.tuples(st.sampled_from(ACTIONS), st.booleans()), min_size=1, max_size=25)


@settings(
    max_examples=300,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
@given(initial=etats_initiaux(), actions=sequences)
def test_property_21_machine_etats_transitions(initial, actions):
    etat = initial
    verdict0 = initial.verdict
    for action, confirmer in actions:
        avant = etat
        modele_avant = to_model(avant)
        attendu, code = oracle_step(modele_avant, action, confirmer)
        try:
            apres = transition(avant, action, maintenant=NOW, confirmer=confirmer)
        except TransitionInterdite as exc:
            # refus : le modèle l'attend, avec le bon code ; état inchangé (22.12)
            assert attendu is None, f"{action} refusée à tort depuis {avant}"
            assert exc.code == code
            assert avant == etat
            assert to_model(etat) == modele_avant
            continue
        # transition autorisée
        assert attendu is not None, f"{action} autorisée à tort depuis {avant}"
        assert to_model(apres) == attendu
        etat = apres

        # exactement une colonne valide, conforme à l'oracle
        col = colonne_de(etat)
        assert col in ("tri", "entretien", "decision")
        assert col == oracle_colonne(attendu[0], attendu[2], attendu[3])

        # le verdict n'est jamais modifié
        assert etat.verdict == verdict0

        # décision exigeant la bonne colonne source
        if action == "accepter":
            assert colonne_de(avant) == "decision" and avant.entretien_termine_le is not None
            assert etat.decision_finale == "accepter"
        if action == "refuser":
            assert colonne_de(avant) in ("tri", "decision")
            assert etat.decision_finale == "refuser"
        if action == "selectionner_entretien":
            assert colonne_de(avant) == "tri" and col == "entretien"
        if action == "retirer_selection":
            assert colonne_de(avant) == "entretien" and col == "tri"
            assert etat.selection_entretien_le is None
        if action == "annuler_decision":
            assert etat.decision_finale is None
            assert col == ("decision" if etat.entretien_termine_le is not None else "tri")
        if action == "cloturer_entretien":
            assert col == "decision" and etat.entretien_termine_le is not None

        # décision avant clôture uniquement par refus direct (depuis tri)
        if col == "decision" and etat.entretien_termine_le is None:
            assert etat.decision_finale == "refuser"
            assert avant.entretien_termine_le is None
            assert kanban.statut_evaluation_attendu(etat) == "non_applicable"
