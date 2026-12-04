"""Tests du FiltreQuestionsSensibles (exigences 11.7, 11.10)."""

import pytest
from hypothesis import given, settings, strategies as st

from app.services.filtre_questions_sensibles import (
    MARQUEURS_PAR_THEME,
    est_sensible,
    filtrer_questions,
)

SENSIBLES = [
    "Quel âge avez-vous ?",
    "Êtes-vous enceinte ?",
    "Avez-vous des enfants ?",
    "De quelle origine êtes-vous ?",
    "Quelle est votre religion ?",
    "QUEL AGE AVEZ-VOUS ?",
    "Etes-vous marié ?",
    "Avez-vous des problèmes de santé ?",
    "How old are you?",
    "Are you married?",
    "Do you have health problems?",
    "What is your religion?",
    "Are you pregnant?",
]

LEGITIMES = [
    "Quelle est votre disponibilité ?",
    "Êtes-vous mobile géographiquement ?",
    "Quelles sont vos prétentions salariales ?",
    "Avez-vous le permis de conduire ?",
    "Acceptez-vous des horaires décalés ?",
    "Quel est votre niveau d'anglais ?",
    "Combien de personnes encadriez-vous ?",
    "Pouvez-vous détailler votre expérience en gestion de stock ?",
    "What is your notice period?",
]


@pytest.mark.parametrize("q", SENSIBLES)
def test_questions_sensibles_detectees(q):
    assert est_sensible(q)


@pytest.mark.parametrize("q", LEGITIMES)
def test_questions_legitimes_non_detectees(q):
    assert not est_sensible(q)


def test_texte_vide():
    assert not est_sensible("")


def test_filtrer_questions_sans_remplacement():
    entree = [LEGITIMES[0], SENSIBLES[0], LEGITIMES[1], SENSIBLES[2]]
    gardees, ecartees = filtrer_questions(entree)
    assert gardees == [LEGITIMES[0], LEGITIMES[1]]
    assert ecartees == [SENSIBLES[0], SENSIBLES[2]]
    assert len(gardees) + len(ecartees) == len(entree)


_TOUS = sorted({m for ms in MARQUEURS_PAR_THEME.values() for m in ms})


# Feature: rh-du-futur-recrutement, Property 12: Filtrage des questions sensibles
# **Validates: Requirements 11.7, 11.10**
@settings(max_examples=100)
@given(
    marqueur=st.sampled_from(_TOUS),
    prefixe=st.text(alphabet="abcdefghij ", max_size=20),
    suffixe=st.text(alphabet="abcdefghij ", max_size=20),
    majuscule=st.booleans(),
)
def test_property_marqueur_sensible_toujours_detecte(marqueur, prefixe, suffixe, majuscule):
    m = marqueur.upper() if majuscule else marqueur
    texte = f"{prefixe} {m} {suffixe}?"
    assert est_sensible(texte)
