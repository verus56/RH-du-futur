"""Feature: rh-du-futur-recrutement, Property 4: Important non rempli déclasse en « A examiner ».

**Validates: Requirements 5.9**
"""

from hypothesis import given, settings, strategies as st

from app.models.enums import NiveauCritere as N, StatutCritere as S
from app.services.moteur_regles import StatutCritereAvecNiveau as C, calcule_verdict

statuts = st.sampled_from(list(S))
statuts_non_bloquants = st.sampled_from([S.REMPLI, S.PARTIEL, S.INCONNU])


def _construit(n_elim, importants, apprecies):
    d = {}
    for i in range(n_elim):
        d[f"elim_{i}"] = C(N.ELIMINATOIRE, S.REMPLI, f"E{i}")
    for i, s in enumerate(importants):
        d[f"imp_{i}"] = C(N.IMPORTANT, s, f"I{i}")
    for i, s in enumerate(apprecies):
        d[f"app_{i}"] = C(N.APPRECIE, s, f"A{i}")
    return d


@settings(max_examples=200)
@given(
    n_elim=st.integers(0, 4),
    importants=st.lists(statuts, min_size=1, max_size=6).filter(lambda l: S.NON_REMPLI in l),
    apprecies=st.lists(statuts, max_size=3),
)
def test_important_non_rempli_donne_a_examiner(n_elim, importants, apprecies):
    # Feature: rh-du-futur-recrutement, Property 4: Important non rempli déclasse en « A examiner »
    assert calcule_verdict(_construit(n_elim, importants, apprecies)).verdict == "a_examiner"


@settings(max_examples=200)
@given(
    n_elim=st.integers(0, 4),
    importants=st.lists(statuts_non_bloquants, max_size=6),
    apprecies=st.lists(statuts, max_size=3),
)
def test_sans_important_non_rempli_donne_a_rencontrer(n_elim, importants, apprecies):
    # Feature: rh-du-futur-recrutement, Property 4: Important non rempli déclasse en « A examiner »
    assert calcule_verdict(_construit(n_elim, importants, apprecies)).verdict == "a_rencontrer"
