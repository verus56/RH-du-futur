"""Property 2 : aucun éliminatoire manquant n'autorise « A rencontrer ».

Feature: rh-du-futur-recrutement, Property 2: Invariant — aucun éliminatoire manquant n'autorise « A rencontrer »
**Validates: Requirements 5.2, 5.4, 18.11**
"""

from hypothesis import given, settings, strategies as st

from app.models.enums import NiveauCritere, StatutCritere
from app.services.moteur_regles import StatutCritereAvecNiveau, calcule_verdict

_critere = st.builds(
    StatutCritereAvecNiveau,
    niveau=st.sampled_from(list(NiveauCritere)),
    statut=st.sampled_from(list(StatutCritere)),
    est_francais=st.booleans(),
)
_criteres = st.dictionaries(st.text(min_size=1, max_size=8), _critere, max_size=12)


# Feature: rh-du-futur-recrutement, Property 2: Invariant — aucun éliminatoire manquant n'autorise « A rencontrer »
@settings(max_examples=300, deadline=None)
@given(_criteres)
def test_aucun_eliminatoire_manquant_n_autorise_a_rencontrer(criteres):
    verdict = calcule_verdict(criteres).verdict
    elim = [c for c in criteres.values() if c.niveau == NiveauCritere.ELIMINATOIRE]
    imp = [c for c in criteres.values() if c.niveau == NiveauCritere.IMPORTANT]

    if any(c.statut != StatutCritere.REMPLI for c in elim):
        assert verdict != "a_rencontrer"
    if verdict == "a_rencontrer":
        assert all(c.statut == StatutCritere.REMPLI for c in elim)
        assert not any(c.statut == StatutCritere.NON_REMPLI for c in imp)
