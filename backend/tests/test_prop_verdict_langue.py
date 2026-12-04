"""Property 3 : protection linguistique isolée."""

from hypothesis import given, settings, strategies as st

from app.models.enums import NiveauCritere, StatutCritere
from app.services.moteur_regles import StatutCritereAvecNiveau as S, calcule_verdict

_NOMS = st.sampled_from(["Karim Benzema", "Marie Dupont", "Li Wei", "CV_03", "", "Dupont-Müller"])
_STATUTS = st.sampled_from(list(StatutCritere))
_NIVEAUX_AUTRES = st.sampled_from([NiveauCritere.IMPORTANT, NiveauCritere.APPRECIE])
_CLES = st.text(alphabet="abcdefghijklmnopqrstuvwxyz_", min_size=1, max_size=8)


@st.composite
def _scenario(draw):
    cles = draw(st.lists(_CLES, min_size=1, max_size=6, unique=True))
    cle_fr = cles[0]
    nom = draw(_NOMS)
    statut_fr = draw(st.sampled_from([StatutCritere.NON_REMPLI, StatutCritere.PARTIEL]))
    statuts = {cle_fr: S(NiveauCritere.ELIMINATOIRE, statut_fr, libelle=f"Français {nom}",
                         est_francais=True, citation=None)}
    for k in cles[1:]:
        if draw(st.booleans()):
            statuts[k] = S(NiveauCritere.ELIMINATOIRE, StatutCritere.REMPLI, libelle=nom)
        else:
            # important / apprécié : n'importe quel statut, ne doit pas changer le verdict
            statuts[k] = S(draw(_NIVEAUX_AUTRES), draw(_STATUTS), libelle=nom)
    return statuts


# Feature: rh-du-futur-recrutement, Property 3: Protection linguistique isolée
# **Validates: Requirements 6.1, 6.5, 6.7**
@settings(max_examples=200, deadline=None)
@given(_scenario())
def test_francais_seul_eliminatoire_defaillant_donne_a_examiner(statuts):
    r = calcule_verdict(statuts)
    assert r.verdict == "a_examiner"
    assert r.verdict != "non_retenu"
    assert "langue" in r.motif_principal.lower()
    assert any("protection_linguistique : appliquée" in x for x in r.regles_appliquees)


# Feature: rh-du-futur-recrutement, Property 3: Protection linguistique isolée
# **Validates: Requirements 6.1, 6.5, 6.7**
@settings(max_examples=200, deadline=None)
@given(_scenario(), _NOMS, _NOMS)
def test_identite_sans_effet_sur_le_verdict(statuts, nom_a, nom_b):
    def avec_nom(nom):
        return {k: S(c.niveau, c.statut, libelle=nom, est_francais=c.est_francais) for k, c in statuts.items()}

    a, b = calcule_verdict(avec_nom(nom_a)), calcule_verdict(avec_nom(nom_b))
    assert a.verdict == b.verdict == "a_examiner"


# Feature: rh-du-futur-recrutement, Property 3: Protection linguistique isolée
# **Validates: Requirements 6.1, 6.5, 6.7**
@settings(max_examples=200, deadline=None)
@given(_scenario(), st.sampled_from([StatutCritere.NON_REMPLI]), _NOMS)
def test_autre_eliminatoire_non_rempli_donne_non_retenu(statuts, statut_autre, nom):
    statuts = dict(statuts)
    statuts["zz_autre_elim"] = S(NiveauCritere.ELIMINATOIRE, statut_autre, libelle=nom)
    r = calcule_verdict(statuts)
    assert r.verdict == "non_retenu"
