"""Tests unitaires de ``app.kanban`` (exigences 21.2-21.4, 22.2, 22.4, 22.10, 22.12)."""

from __future__ import annotations

import itertools
from datetime import datetime, timezone

import pytest

from app.kanban import (
    ACTIONS,
    COLONNES,
    EtatKanban,
    TransitionInterdite,
    colonne_de,
    sous_groupe_de,
    statut_evaluation_attendu,
    transition,
)

T = datetime(2025, 1, 1, tzinfo=timezone.utc)


def etat(**kw) -> EtatKanban:
    base = dict(verdict="a_rencontrer", etat_traitement="termine")
    base.update(kw)
    return EtatKanban(**base)


def tous_les_etats():
    for v, tr, sel, clo, dec, dem in itertools.product(
        (None, "a_rencontrer", "a_examiner", "non_retenu"),
        ("en_cours", "termine", "a_traiter_manuellement", "erreur"),
        (None, T),
        (None, T),
        (None, "accepter", "refuser"),
        (False, True),
    ):
        yield EtatKanban(v, tr, sel, clo, dec, dem)


def test_exactement_une_colonne_sur_tout_l_espace_d_etats():
    n = 0
    for e in tous_les_etats():
        assert colonne_de(e) in COLONNES
        n += 1
    assert n == 4 * 4 * 2 * 2 * 3 * 2


def test_placement_exemples():
    assert colonne_de(etat()) == "tri"
    assert colonne_de(etat(selection_entretien_le=T)) == "entretien"
    assert colonne_de(etat(selection_entretien_le=T, entretien_termine_le=T)) == "decision"
    assert colonne_de(etat(decision_finale="refuser")) == "decision"


def test_sous_groupes():
    assert sous_groupe_de(etat(verdict="non_retenu")) == "non_retenu"
    assert sous_groupe_de(etat(verdict=None)) == "sans_verdict"
    assert sous_groupe_de(etat(etat_traitement="en_cours")) == "sans_verdict"
    assert sous_groupe_de(etat(selection_entretien_le=T)) is None
    assert sous_groupe_de(etat(entretien_termine_le=T)) == "sans_decision"
    assert sous_groupe_de(etat(decision_finale="accepter", entretien_termine_le=T)) == "acceptes"
    refus = etat(decision_finale="refuser")
    assert sous_groupe_de(refus) == "refuses"
    assert statut_evaluation_attendu(refus) == "non_applicable"
    assert statut_evaluation_attendu(etat(decision_finale="refuser", entretien_termine_le=T)) is None


def test_selectionner_tout_verdict_et_conserve_le_verdict():
    for v in (None, "a_rencontrer", "a_examiner", "non_retenu"):
        n = transition(etat(verdict=v), "selectionner_entretien", maintenant=T)
        assert colonne_de(n) == "entretien" and n.verdict == v and n.selection_entretien_le == T


def test_selectionner_interdit():
    with pytest.raises(TransitionInterdite) as ei:
        transition(etat(etat_traitement="en_cours"), "selectionner_entretien", maintenant=T)
    assert ei.value.code == "transition_interdite"
    for e in (
        etat(selection_entretien_le=T),
        etat(decision_finale="refuser"),
        etat(entretien_termine_le=T),
    ):
        with pytest.raises(TransitionInterdite):
            transition(e, "selectionner_entretien", maintenant=T)


def test_retirer_selection():
    n = transition(etat(selection_entretien_le=T), "retirer_selection")
    assert colonne_de(n) == "tri" and n.selection_entretien_le is None
    en_cours = etat(selection_entretien_le=T, entretien_demarre=True)
    with pytest.raises(TransitionInterdite) as ei:
        transition(en_cours, "retirer_selection")
    assert ei.value.code == "confirmation_requise"
    assert colonne_de(transition(en_cours, "retirer_selection", confirmer=True)) == "tri"
    for e in (etat(), etat(selection_entretien_le=T, entretien_termine_le=T)):
        with pytest.raises(TransitionInterdite) as ei:
            transition(e, "retirer_selection", confirmer=True)
        assert ei.value.code == "transition_interdite"


def test_cloture_automatique_et_idempotente():
    n = transition(etat(selection_entretien_le=T), "cloturer_entretien", maintenant=T, motif_cloture="fin")
    assert colonne_de(n) == "decision" and n.motif_cloture == "fin"
    assert transition(n, "cloturer_entretien", maintenant=datetime(2030, 1, 1)) is n
    assert colonne_de(transition(etat(), "cloturer_entretien", maintenant=T)) == "decision"


def test_refuser_depuis_tri_et_decision():
    n = transition(etat(), "refuser")
    assert colonne_de(n) == "decision" and sous_groupe_de(n) == "refuses"
    n2 = transition(etat(entretien_termine_le=T), "refuser")
    assert n2.decision_finale == "refuser"
    for e in (etat(selection_entretien_le=T), n, etat(entretien_termine_le=T, decision_finale="accepter")):
        with pytest.raises(TransitionInterdite):
            transition(e, "refuser")


def test_accepter():
    n = transition(etat(entretien_termine_le=T), "accepter")
    assert sous_groupe_de(n) == "acceptes"
    for e in (etat(), etat(selection_entretien_le=T), etat(decision_finale="refuser"), n):
        with pytest.raises(TransitionInterdite):
            transition(e, "accepter")


def test_annuler_decision():
    clos = transition(etat(entretien_termine_le=T), "accepter")
    assert colonne_de(transition(clos, "annuler_decision")) == "decision"
    direct = transition(etat(), "refuser")
    assert colonne_de(transition(direct, "annuler_decision")) == "tri"
    for e in (etat(), etat(entretien_termine_le=T), etat(selection_entretien_le=T)):
        with pytest.raises(TransitionInterdite):
            transition(e, "annuler_decision")


def test_action_inconnue_interdite():
    with pytest.raises(TransitionInterdite):
        transition(etat(), "deplacer_en_decision", maintenant=T)


def test_pas_de_placement_en_decision_avant_cloture_sauf_refus():
    """22.12 : seules les actions refuser (depuis tri) et cloture mènent à decision depuis un état cohérent."""
    for e in tous_les_etats():
        if colonne_de(e) == "decision":
            continue
        for a in ACTIONS:
            try:
                n = transition(e, a, maintenant=T, confirmer=True)
            except TransitionInterdite:
                continue
            if colonne_de(n) == "decision":
                assert a in ("refuser", "cloturer_entretien")
            assert colonne_de(n) in COLONNES


def test_pas_de_mutation():
    e = etat()
    transition(e, "refuser")
    assert e.decision_finale is None
