from datetime import datetime, timezone

from hypothesis import given, strategies as st

from app.models.enums import NiveauCritere as N, StatutCritere as S
from app.models.schemas import ExperienceProfil, ProfilStructure
from app.services.moteur_regles import (
    StatutCritereAvecNiveau as C,
    applique_equivalence_formation,
    calcule_statut_management,
    calcule_verdict,
)


def exp(mois, taille, hier=True):
    return ExperienceProfil(poste="x", duree_mois=mois, taille_equipe=taille,
                            est_encadrement_hierarchique=hier, citation="c")


def offre(mgmt, wms, fr, en=S.REMPLI, form=S.REMPLI, hor=S.REMPLI, sec=S.REMPLI):
    return {
        "management": C(N.ELIMINATOIRE, mgmt, "Management"),
        "wms": C(N.ELIMINATOIRE, wms, "WMS"),
        "francais": C(N.ELIMINATOIRE, fr, "Français", est_francais=True),
        "anglais": C(N.IMPORTANT, en),
        "formation": C(N.IMPORTANT, form),
        "horaires": C(N.IMPORTANT, hor),
        "securite": C(N.APPRECIE, sec),
    }


# --- management ---
def test_management_rempli_60_mois_30plus():
    assert calcule_statut_management([exp(84, 45)]) == S.REMPLI
    assert calcule_statut_management([exp(30, 30), exp(30, 40)]) == S.REMPLI


def test_management_partiel():
    assert calcule_statut_management([exp(36, 14)]) == S.PARTIEL
    assert calcule_statut_management([exp(72, 15)]) == S.PARTIEL
    assert calcule_statut_management([exp(24, 10)]) == S.PARTIEL


def test_management_non_rempli():
    assert calcule_statut_management([exp(60, 8)]) == S.NON_REMPLI  # Inès
    assert calcule_statut_management([exp(23, 50)]) == S.NON_REMPLI
    assert calcule_statut_management([exp(120, None, hier=False)]) == S.NON_REMPLI  # Thomas
    assert calcule_statut_management(ProfilStructure()) == S.NON_REMPLI


def test_management_inconnu_si_taille_manquante():
    assert calcule_statut_management([exp(48, None)]) == S.INCONNU
    # seuil déjà atteint : pas d'inconnu
    assert calcule_statut_management([exp(36, 14), exp(12, None)]) == S.PARTIEL
    assert calcule_statut_management([exp(70, 40), exp(12, None)]) == S.REMPLI


# --- équivalence formation ---
def test_equivalence_formation():
    assert applique_equivalence_formation(S.NON_REMPLI, 60) == S.REMPLI
    assert applique_equivalence_formation(S.INCONNU, 72) == S.REMPLI
    assert applique_equivalence_formation(S.NON_REMPLI, 59) == S.NON_REMPLI
    assert applique_equivalence_formation(S.PARTIEL, 10) == S.PARTIEL


# --- six cas attendus ---
def test_karim_a_rencontrer():
    assert calcule_verdict(offre(S.REMPLI, S.REMPLI, S.REMPLI)).verdict == "a_rencontrer"


def test_lea_a_examiner():
    assert calcule_verdict(offre(S.PARTIEL, S.REMPLI, S.REMPLI)).verdict == "a_examiner"


def test_thomas_non_retenu():
    r = calcule_verdict(offre(S.NON_REMPLI, S.REMPLI, S.REMPLI))
    assert r.verdict == "non_retenu" and r.motif_principal


def test_ines_non_retenu():
    assert calcule_verdict(offre(S.NON_REMPLI, S.NON_REMPLI, S.REMPLI)).verdict == "non_retenu"


def test_paul_a_examiner():
    assert calcule_verdict(offre(S.PARTIEL, S.PARTIEL, S.REMPLI)).verdict == "a_examiner"


def test_ana_protection_linguistique():
    for fr in (S.PARTIEL, S.NON_REMPLI):
        r = calcule_verdict(offre(S.REMPLI, S.REMPLI, fr))
        assert r.verdict == "a_examiner"
        assert "langue" in r.motif_principal
        assert r.regles_appliquees[0].startswith("6.1") and "appliquée" in r.regles_appliquees[0]


# --- règles diverses ---
def test_francais_plus_autre_non_rempli_reste_non_retenu():
    assert calcule_verdict(offre(S.NON_REMPLI, S.REMPLI, S.NON_REMPLI)).verdict == "non_retenu"


def test_francais_non_rempli_et_autre_partiel_non_retenu():
    assert calcule_verdict(offre(S.PARTIEL, S.REMPLI, S.NON_REMPLI)).verdict == "non_retenu"


def test_francais_inconnu_a_examiner():
    assert calcule_verdict(offre(S.REMPLI, S.REMPLI, S.INCONNU)).verdict == "a_examiner"


def test_important_non_rempli_a_examiner():
    assert calcule_verdict(offre(S.REMPLI, S.REMPLI, S.REMPLI, en=S.NON_REMPLI)).verdict == "a_examiner"


def test_important_partiel_inconnu_a_rencontrer():
    r = calcule_verdict(offre(S.REMPLI, S.REMPLI, S.REMPLI, en=S.INCONNU, hor=S.PARTIEL))
    assert r.verdict == "a_rencontrer"


def test_apprecie_sans_effet():
    for s in S:
        assert calcule_verdict(offre(S.REMPLI, S.REMPLI, S.REMPLI, sec=s)).verdict == "a_rencontrer"


def test_trace_et_date():
    d = datetime(2026, 1, 1, tzinfo=timezone.utc)
    r = calcule_verdict(offre(S.NON_REMPLI, S.REMPLI, S.REMPLI), calcule_le=d)
    assert r.calcule_le == d
    assert len(r.regles_appliquees) == 5


# --- sanity pureté / déterminisme ---
statuts = st.sampled_from(list(S))


@given(statuts, statuts, statuts, statuts, statuts, statuts, statuts)
def test_deterministe_et_total(m, w, f, a, fo, h, se):
    d = datetime(2026, 1, 1, tzinfo=timezone.utc)
    o = offre(m, w, f, a, fo, h, se)
    r1, r2 = calcule_verdict(o, calcule_le=d), calcule_verdict(dict(reversed(list(o.items()))), calcule_le=d)
    assert r1 == r2
    assert r1.verdict in {"a_rencontrer", "a_examiner", "non_retenu"}
    assert r1.verdict == calcule_verdict(offre(m, w, f, a, fo, h, S.REMPLI), calcule_le=d).verdict
