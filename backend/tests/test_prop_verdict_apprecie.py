"""Property 5 : indifférence aux critères appréciés."""

from hypothesis import given, settings, strategies as st

from app.models.enums import NiveauCritere, StatutCritere
from app.services.moteur_regles import StatutCritereAvecNiveau, calcule_verdict

statuts = st.sampled_from(list(StatutCritere))


def _crit(niveau, statut, est_francais=False):
    return StatutCritereAvecNiveau(niveau=niveau, statut=statut, est_francais=est_francais)


@st.composite
def base(draw):
    """Critères éliminatoires/importants (clés e*, i*)."""
    d = {}
    for i, s in enumerate(draw(st.lists(statuts, max_size=5))):
        d[f"e{i}"] = _crit(NiveauCritere.ELIMINATOIRE, s, est_francais=(i == 0 and draw(st.booleans())))
    for i, s in enumerate(draw(st.lists(statuts, max_size=5))):
        d[f"i{i}"] = _crit(NiveauCritere.IMPORTANT, s)
    return d


def _apprecies(lst):
    return {f"a{i}": _crit(NiveauCritere.APPRECIE, s) for i, s in enumerate(lst)}


# Feature: rh-du-futur-recrutement, Property 5: Indifférence aux critères appréciés
# **Validates: Requirements 5.12**
@settings(max_examples=200, deadline=None)
@given(b=base(), a1=st.lists(statuts, max_size=6), a2=st.lists(statuts, max_size=6))
def test_verdict_independant_des_criteres_apprecies(b, a1, a2):
    v0 = calcule_verdict(b).verdict
    v1 = calcule_verdict({**b, **_apprecies(a1)}).verdict
    v2 = calcule_verdict({**b, **_apprecies(a2)}).verdict
    assert v0 == v1 == v2
