"""Property 6 : classification du Statut_Calculé du management.

Feature: rh-du-futur-recrutement, Property 6: Classification du Statut_Calculé du management
**Validates: Requirements 4.6, 4.9, 18.14**
"""

from __future__ import annotations

from hypothesis import given, settings, strategies as st

from app.models.enums import StatutCritere
from app.models.schemas import ExperienceProfil
from app.services.moteur_regles import calcule_statut_management


def exp(mois: int, taille: int | None, hier: bool = True) -> ExperienceProfil:
    return ExperienceProfil(
        poste="Poste",
        duree_mois=mois,
        taille_equipe=taille,
        est_encadrement_hierarchique=hier,
        citation="Poste",
    )


def oracle(experiences: list[ExperienceProfil]) -> StatutCritere:
    """Oracle indépendant écrit depuis le texte des exigences 4.6 et 4.9."""
    sup = [e for e in experiences if e.est_encadrement_hierarchique]
    m30 = sum(e.duree_mois for e in sup if e.taille_equipe is not None and e.taille_equipe >= 30)
    m10 = sum(e.duree_mois for e in sup if e.taille_equipe is not None and e.taille_equipe >= 10)
    if m30 >= 60:
        return StatutCritere.REMPLI
    if m10 >= 24:
        return StatutCritere.PARTIEL
    if any(e.taille_equipe is None for e in sup):
        return StatutCritere.INCONNU
    return StatutCritere.NON_REMPLI


experience_st = st.builds(
    exp,
    mois=st.integers(min_value=0, max_value=100),
    taille=st.one_of(
        st.none(),
        st.sampled_from([0, 1, 8, 9, 10, 11, 29, 30, 31]),
        st.integers(min_value=0, max_value=100),
    ),
    hier=st.booleans(),
)


# Feature: rh-du-futur-recrutement, Property 6: Classification du Statut_Calculé du management
@settings(max_examples=300, deadline=None)
@given(st.lists(experience_st, max_size=6))
def test_property_6_classification_management(experiences):
    assert calcule_statut_management(experiences) == oracle(experiences)


def test_60_mois_equipe_30_rempli():
    assert calcule_statut_management([exp(60, 30)]) == StatutCritere.REMPLI


def test_59_mois_equipe_30_partiel():
    assert calcule_statut_management([exp(59, 30)]) == StatutCritere.PARTIEL


def test_29_personnes_60_mois_partiel():
    assert calcule_statut_management([exp(60, 29)]) == StatutCritere.PARTIEL


def test_cumul_de_plusieurs_experiences_30_plus():
    assert calcule_statut_management([exp(30, 40), exp(30, 30)]) == StatutCritere.REMPLI


def test_24_mois_equipe_10_partiel():
    assert calcule_statut_management([exp(24, 10)]) == StatutCritere.PARTIEL


def test_23_mois_equipe_10_non_rempli():
    assert calcule_statut_management([exp(23, 10)]) == StatutCritere.NON_REMPLI


def test_9_personnes_non_rempli():
    assert calcule_statut_management([exp(60, 9)]) == StatutCritere.NON_REMPLI


def test_taille_manquante_inconnu():
    assert calcule_statut_management([exp(36, None)]) == StatutCritere.INCONNU


def test_taille_manquante_avec_seuil_atteint_prime():
    assert calcule_statut_management([exp(24, 10), exp(12, None)]) == StatutCritere.PARTIEL


def test_pas_de_supervision_hierarchique_thomas():
    # Thomas : référent/animation d'équipe sans lien hiérarchique
    assert calcule_statut_management([exp(60, 35, hier=False)]) == StatutCritere.NON_REMPLI
    assert calcule_statut_management([]) == StatutCritere.NON_REMPLI


def test_ines_8_personnes_non_rempli():
    assert calcule_statut_management([exp(48, 8)]) == StatutCritere.NON_REMPLI
