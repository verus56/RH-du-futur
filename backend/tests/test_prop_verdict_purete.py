"""Property 1 : pureté et totalité du Moteur_Règles.

Feature: rh-du-futur-recrutement, Property 1: Pureté et totalité du Moteur_Règles
**Validates: Requirements 5.1, 5.5, 18.10, 18.15**
"""

from datetime import datetime, timezone

from hypothesis import given, settings, strategies as st

from app.models.enums import NiveauCritere, StatutCritere
from app.services.moteur_regles import StatutCritereAvecNiveau, calcule_verdict

VERDICTS = {"a_rencontrer", "a_examiner", "non_retenu"}
FIXE = datetime(2024, 1, 1, tzinfo=timezone.utc)

critere = st.builds(
    StatutCritereAvecNiveau,
    niveau=st.sampled_from(list(NiveauCritere)),
    statut=st.sampled_from(list(StatutCritere)),
    libelle=st.text(max_size=20),
    citation=st.one_of(st.none(), st.text(max_size=30)),
    est_francais=st.booleans(),
    explication=st.text(max_size=20),
)
entrees = st.dictionaries(st.text(min_size=1, max_size=8), critere, max_size=10)


# Feature: rh-du-futur-recrutement, Property 1: Pureté et totalité du Moteur_Règles
@settings(max_examples=200, deadline=None)
@given(statuts=entrees)
def test_verdict_pur_et_total(statuts):
    r1 = calcule_verdict(statuts, calcule_le=FIXE)
    r2 = calcule_verdict(dict(reversed(list(statuts.items()))), calcule_le=FIXE)
    assert r1.verdict in VERDICTS
    assert r1.regles_appliquees
    assert all(isinstance(x, str) and x for x in r1.regles_appliquees)
    assert r1.motif_principal
    assert r1 == r2  # déterminisme, indépendant de l'ordre d'insertion
    # sans horodatage injecté, seul calcule_le peut différer
    r3 = calcule_verdict(statuts)
    assert r3.model_dump(exclude={"calcule_le"}) == r1.model_dump(exclude={"calcule_le"})
