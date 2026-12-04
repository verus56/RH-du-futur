"""Test exhaustif de la table de décision du verdict (tâche 15.3).

Offre de référence ORV-LOG-2611 : éliminatoires = management, WMS, français ;
importants = anglais, formation, disponibilité ; apprécié = un critère de bonus.
On énumère 4^6 = 4096 combinaisons et on compare à un oracle écrit depuis le texte des exigences.
Exigences : 18.9, 18.15, 5.9, 6.1 (et 5.2, 5.3, 5.4).
"""

import itertools
import random

import pytest

from app.models.enums import NiveauCritere, StatutCritere
from app.services.moteur_regles import StatutCritereAvecNiveau as S, calcule_verdict

STATUTS = list(StatutCritere)
ELIM = ["management", "wms", "francais"]
IMPORTANTS = ["anglais", "formation", "disponibilite"]
NR, PA, IN, RE = (StatutCritere.NON_REMPLI, StatutCritere.PARTIEL,
                  StatutCritere.INCONNU, StatutCritere.REMPLI)


def _statuts(elim, imp, apprecie=None):
    d = {}
    for code, st in zip(ELIM, elim):
        d[code] = S(NiveauCritere.ELIMINATOIRE, st, libelle=code, est_francais=(code == "francais"))
    for code, st in zip(IMPORTANTS, imp):
        d[code] = S(NiveauCritere.IMPORTANT, st, libelle=code)
    if apprecie is not None:
        d["bonus"] = S(NiveauCritere.APPRECIE, apprecie, libelle="bonus")
    return d


def oracle(elim, imp):
    """Verdict et règle attendus, d'après les exigences (ordre fixe 6.1, 5.4, 5.3, 5.9, 5.2)."""
    defaillants = [(c, s) for c, s in zip(ELIM, elim) if s != RE]
    # 6.1 : le français est le seul éliminatoire défaillant, non rempli ou partiel
    if len(defaillants) == 1 and defaillants[0][0] == "francais" and defaillants[0][1] in (NR, PA):
        return "a_examiner", "6.1"
    if any(s == NR for _, s in defaillants):
        return "non_retenu", "5.4"
    if any(s in (PA, IN) for _, s in defaillants):
        return "a_examiner", "5.3"
    if any(s == NR for s in imp):
        return "a_examiner", "5.9"
    return "a_rencontrer", "5.2"


def _regle_appliquee(r):
    app = [x.split(" ")[0] for x in r.regles_appliquees if x.endswith(" : appliquée")]
    return app


COMBOS = list(itertools.product(STATUTS, repeat=6))


def test_nombre_de_combinaisons():
    assert len(COMBOS) == 4 ** 6 == 4096


def test_table_de_decision_exhaustive():
    verdicts_vus = set()
    for combo in COMBOS:
        elim, imp = combo[:3], combo[3:]
        r = calcule_verdict(_statuts(elim, imp))
        attendu, regle = oracle(elim, imp)
        assert r.verdict in {"a_rencontrer", "a_examiner", "non_retenu"}, combo
        assert r.verdict == attendu, (combo, r.verdict, attendu)
        assert r.motif_principal.strip(), combo
        assert r.regles_appliquees, combo
        # exactement une règle déterminante, celle prévue par l'oracle
        assert _regle_appliquee(r) == [regle], (combo, r.regles_appliquees)
        verdicts_vus.add(r.verdict)
    assert verdicts_vus == {"a_rencontrer", "a_examiner", "non_retenu"}


def test_criteres_apprecies_sans_effet_sur_echantillon():
    rng = random.Random(2611)
    echantillon = rng.sample(COMBOS, 400)
    n = 0
    for combo in echantillon:
        elim, imp = combo[:3], combo[3:]
        base = calcule_verdict(_statuts(elim, imp))
        for ap in STATUTS:
            r = calcule_verdict(_statuts(elim, imp, ap))
            assert r.verdict == base.verdict == oracle(elim, imp)[0], (combo, ap)
            assert r.regles_appliquees and r.motif_principal
            n += 1
    assert n == 1600


def test_tous_eliminatoires_remplis_un_important_non_rempli_donne_a_examiner():
    # Exigences 5.9, 18.15
    for i in range(3):
        imp = [RE, RE, RE]
        imp[i] = NR
        r = calcule_verdict(_statuts([RE, RE, RE], imp))
        assert r.verdict == "a_examiner"
        assert any("5.9" in x and "appliquée" in x and "non applicable" not in x
                   for x in r.regles_appliquees)
    # important partiel/inconnu ne déclenche pas 5.9
    for st in (PA, IN):
        assert calcule_verdict(_statuts([RE] * 3, [st, RE, RE])).verdict == "a_rencontrer"


def test_protection_linguistique():
    # Exigence 6.1 : français seul défaillant, non rempli ou partiel => a_examiner
    for st in (NR, PA):
        r = calcule_verdict(_statuts([RE, RE, st], [RE] * 3))
        assert r.verdict == "a_examiner"
        assert "langue" in r.motif_principal.lower()
    # français inconnu seul => a_examiner par 5.3, pas par 6.1
    r = calcule_verdict(_statuts([RE, RE, IN], [RE] * 3))
    assert r.verdict == "a_examiner" and _regle_appliquee(r) == ["5.3"]
    # un autre éliminatoire non rempli écarte la protection
    assert calcule_verdict(_statuts([NR, RE, NR], [RE] * 3)).verdict == "non_retenu"
    assert calcule_verdict(_statuts([RE, NR, PA], [RE] * 3)).verdict == "non_retenu"
    # protection prioritaire sur un important non rempli
    assert _regle_appliquee(calcule_verdict(_statuts([RE, RE, NR], [NR, NR, NR]))) == ["6.1"]


# Vecteurs de statuts des 6 CV d'exemple (management, wms, français | anglais, formation, dispo)
CAS_NOMMES = [
    ("karim", [RE, RE, RE], [RE, RE, RE], "a_rencontrer"),
    ("lea", [PA, RE, RE], [RE, RE, RE], "a_examiner"),
    ("thomas", [NR, RE, RE], [RE, RE, RE], "non_retenu"),
    ("ines", [NR, RE, RE], [RE, RE, RE], "non_retenu"),
    ("paul", [PA, RE, RE], [RE, RE, RE], "a_examiner"),
    ("ana", [RE, RE, PA], [RE, RE, RE], "a_examiner"),
]


@pytest.mark.parametrize("nom,elim,imp,attendu", CAS_NOMMES)
def test_cas_nommes_de_la_spec(nom, elim, imp, attendu):
    r = calcule_verdict(_statuts(elim, imp))
    assert r.verdict == attendu == oracle(elim, imp)[0], nom
    assert r.regles_appliquees and r.motif_principal
    if nom == "ana":
        assert _regle_appliquee(r) == ["6.1"]
