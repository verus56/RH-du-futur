"""Moteur de règles : calcul déterministe du statut de management et du verdict.

Module pur : aucun appel réseau, aucun aléa, aucun accès au texte du CV.
(exigences 4.6, 4.9, 5.x, 6.1, 6.2, 6.3, 6.5, 6.7)
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable, Mapping

from app.models.enums import NiveauCritere, StatutCritere
from app.models.schemas import ExperienceProfil, ProfilStructure, VerdictResult

# Seuils du critère de management (exigence 4.6)
SEUIL_REMPLI_MOIS = 60  # 5 ans, équipes de 30+
TAILLE_REMPLI = 30
SEUIL_PARTIEL_MOIS = 24  # 2 ans, équipes de 10+
TAILLE_PARTIEL = 10
# Règle d'expérience équivalente pour la formation (exigence 6.2)
SEUIL_EXPERIENCE_EQUIVALENTE_MOIS = 60


@dataclass(frozen=True)
class StatutCritereAvecNiveau:
    """Entrée du moteur : jamais de texte brut de CV, seulement niveau et statut."""

    niveau: NiveauCritere
    statut: StatutCritere
    libelle: str = ""
    citation: str | None = None
    est_francais: bool = False  # marque le critère de langue (règle 6.1)
    explication: str = ""  # précision factuelle utilisée dans le motif quand il n'y a pas de citation


# Identifiants de règles (trace d'explicabilité, exigence 5.6)
R_PROTECTION_LINGUISTIQUE = "6.1 protection_linguistique"
R_ELIM_NON_REMPLI = "5.4 eliminatoire_non_rempli"
R_ELIM_PARTIEL_INCONNU = "5.3 eliminatoire_partiel_ou_inconnu"
R_IMPORTANT_NON_REMPLI = "5.9 important_non_rempli"
R_DEFAUT = "5.2 defaut_a_rencontrer"


def _mois_encadrement(experiences: Iterable[ExperienceProfil], taille_min: int) -> int:
    return sum(
        e.duree_mois
        for e in experiences
        if e.est_encadrement_hierarchique
        and e.taille_equipe is not None
        and e.taille_equipe >= taille_min
    )


def calcule_statut_management(profil: ProfilStructure | Iterable[ExperienceProfil]) -> StatutCritere:
    """Statut calculé du management à partir des durées et tailles d'équipe."""
    experiences = list(profil.experiences if isinstance(profil, ProfilStructure) else profil)
    if _mois_encadrement(experiences, TAILLE_REMPLI) >= SEUIL_REMPLI_MOIS:
        return StatutCritere.REMPLI
    if _mois_encadrement(experiences, TAILLE_PARTIEL) >= SEUIL_PARTIEL_MOIS:
        return StatutCritere.PARTIEL
    # Aucun seuil atteint : une expérience d'encadrement sans taille => inconnu (4.9)
    if any(e.est_encadrement_hierarchique and e.taille_equipe is None for e in experiences):
        return StatutCritere.INCONNU
    return StatutCritere.NON_REMPLI


def applique_equivalence_formation(
    statut_formation: StatutCritere, mois_experience_logistique: int
) -> StatutCritere:
    """Formation non remplie mais >= 5 ans en poste logistique => rempli (6.2)."""
    if (
        statut_formation != StatutCritere.REMPLI
        and mois_experience_logistique >= SEUIL_EXPERIENCE_EQUIVALENTE_MOIS
    ):
        return StatutCritere.REMPLI
    return statut_formation


def _desc(critere_id: str, c: StatutCritereAvecNiveau) -> str:
    return c.libelle or critere_id


def _motif(critere_id: str, c: StatutCritereAvecNiveau, prefixe: str) -> str:
    base = f"{prefixe} : « {_desc(critere_id, c)} » est {c.statut.value.replace('_', ' ')}"
    if c.citation:
        return f"{base} (citation : « {c.citation} »)."
    if c.explication:
        return f"{base} ({c.explication})."
    return f"{base} (aucune information ou citation disponible dans le CV)."


def calcule_verdict(
    statuts: Mapping[str, StatutCritereAvecNiveau],
    *,
    calcule_le: datetime | None = None,
) -> VerdictResult:
    """Applique l'ordre fixe : 6.1, 5.4, 5.3, 5.9, 5.2. Les critères appréciés sont ignorés."""
    ordonnes = sorted(statuts.items(), key=lambda kv: kv[0])
    elim = [(k, c) for k, c in ordonnes if c.niveau == NiveauCritere.ELIMINATOIRE]
    imp = [(k, c) for k, c in ordonnes if c.niveau == NiveauCritere.IMPORTANT]

    elim_non_remplis = [(k, c) for k, c in elim if c.statut != StatutCritere.REMPLI]
    elim_non_rempli_strict = [(k, c) for k, c in elim if c.statut == StatutCritere.NON_REMPLI]
    elim_partiel_inconnu = [
        (k, c) for k, c in elim if c.statut in (StatutCritere.PARTIEL, StatutCritere.INCONNU)
    ]
    imp_non_remplis = [(k, c) for k, c in imp if c.statut == StatutCritere.NON_REMPLI]

    # Règle 1 : protection linguistique
    protection = (
        len(elim_non_remplis) == 1
        and elim_non_remplis[0][1].est_francais
        and elim_non_remplis[0][1].statut in (StatutCritere.NON_REMPLI, StatutCritere.PARTIEL)
    )
    # Règle 2..5
    trace: list[str] = []
    verdict: str
    motif: str

    def ev(nom: str, declenchee: bool) -> None:
        trace.append(f"{nom} : {'appliquée' if declenchee else 'non applicable'}")

    ev(R_PROTECTION_LINGUISTIQUE, protection)
    if protection:
        verdict = "a_examiner"
        k, c = elim_non_remplis[0]
        motif = _motif(k, c, "Point de vigilance sur la langue") + (
            " Le français ne suffit pas à écarter automatiquement le candidat."
        )
        return _resultat(verdict, motif, trace, calcule_le, [R_ELIM_NON_REMPLI, R_ELIM_PARTIEL_INCONNU, R_IMPORTANT_NON_REMPLI, R_DEFAUT])

    ev(R_ELIM_NON_REMPLI, bool(elim_non_rempli_strict))
    if elim_non_rempli_strict:
        k, c = elim_non_rempli_strict[0]
        return _resultat("non_retenu", _motif(k, c, "Critère éliminatoire non rempli"), trace, calcule_le,
                         [R_ELIM_PARTIEL_INCONNU, R_IMPORTANT_NON_REMPLI, R_DEFAUT])

    ev(R_ELIM_PARTIEL_INCONNU, bool(elim_partiel_inconnu))
    if elim_partiel_inconnu:
        k, c = elim_partiel_inconnu[0]
        return _resultat("a_examiner", _motif(k, c, "Critère éliminatoire à vérifier"), trace, calcule_le,
                         [R_IMPORTANT_NON_REMPLI, R_DEFAUT])

    ev(R_IMPORTANT_NON_REMPLI, bool(imp_non_remplis))
    if imp_non_remplis:
        k, c = imp_non_remplis[0]
        return _resultat("a_examiner", _motif(k, c, "Critère important non rempli"), trace, calcule_le,
                         [R_DEFAUT])

    ev(R_DEFAUT, True)
    return _resultat(
        "a_rencontrer",
        "Tous les critères éliminatoires sont remplis et aucun critère important n'est non rempli.",
        trace, calcule_le, [],
    )


def _resultat(
    verdict: str,
    motif: str,
    trace: list[str],
    calcule_le: datetime | None,
    non_evaluees: list[str],
) -> VerdictResult:
    # Trace complète : règles évaluées + règles suivantes non atteintes (premier match l'emporte)
    complete = list(trace) + [f"{r} : non évaluée (règle précédente déterminante)" for r in non_evaluees]
    return VerdictResult(
        verdict=verdict,  # type: ignore[arg-type]
        motif_principal=motif,
        regles_appliquees=complete,
        calcule_le=calcule_le or datetime.now(timezone.utc),
    )
