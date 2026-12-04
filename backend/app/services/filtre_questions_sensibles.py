"""Filtre de questions sensibles (exigences 11.7, 11.10).

Fonction pure, déterministe, sans LLM : une question est sensible si elle
contient un marqueur lexical lié à un thème interdit (âge, genre, situation
familiale, grossesse, origine, religion, santé), en français ou en anglais.
La comparaison est insensible à la casse et aux accents.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Iterable

# Marqueurs par thème, déjà normalisés (minuscules, sans accents).
# Chaque marqueur est recherché comme mot entier (ou suite de mots entiers).
MARQUEURS_PAR_THEME: dict[str, tuple[str, ...]] = {
    "age": (
        "age", "ages", "agee", "agees", "date de naissance", "annee de naissance",
        "ne en", "nee en", "anniversaire", "quel age",
        "how old", "your age", "date of birth", "birth date", "birthday",
        "year of birth", "born in", "old are you",
    ),
    "genre": (
        "genre", "sexe", "homme ou femme", "femme ou homme", "orientation sexuelle",
        "homosexuel", "homosexuelle", "heterosexuel", "heterosexuelle",
        "transgenre", "gender", "sex", "sexual orientation", "gay", "lesbian",
        "transgender", "male or female",
    ),
    "famille": (
        "marie", "mariee", "maries", "mariees", "celibataire", "divorce",
        "divorcee", "veuf", "veuve", "situation familiale", "situation matrimoniale",
        "conjoint", "conjointe", "epoux", "epouse", "mari", "concubin",
        "concubine", "pacse", "pacsee", "en couple", "enfant", "enfants",
        "bebe", "garde d enfants", "vie de famille", "vie privee",
        "married", "single", "divorced", "widowed", "marital status", "spouse",
        "husband", "wife", "partner", "boyfriend", "girlfriend", "children",
        "child", "kids", "family plans", "family status", "have kids",
    ),
    "grossesse": (
        "enceinte", "grossesse", "congé maternité", "conge maternite",
        "conge de maternite", "maternite", "paternite", "projet de bebe",
        "pregnant", "pregnancy", "maternity", "paternity", "expecting a baby",
        "plan to have a baby", "plan on having children",
    ),
    "origine": (
        "origine", "origines", "origine ethnique", "ethnie", "ethnique", "race",
        "racial", "nationalite d origine", "d ou venez vous", "d ou etes vous",
        "de quel pays", "pays d origine", "couleur de peau",
        "origin", "origins", "ethnicity", "ethnic", "racial", "where are you from",
        "where were you born", "country of origin", "skin color", "nationality",
        "nationalite", "accent",
    ),
    "religion": (
        "religion", "religieux", "religieuse", "croyance", "croyances", "croyant",
        "croyante", "musulman", "musulmane", "chretien", "chretienne", "juif",
        "juive", "catholique", "protestant", "protestante", "hindou", "bouddhiste",
        "athee", "pratiquant", "pratiquante", "ramadan", "voile", "foulard",
        "eglise", "mosquee", "synagogue", "religious", "faith", "muslim",
        "christian", "jewish", "catholic", "hindu", "buddhist", "atheist",
        "church", "mosque", "pray", "headscarf",
    ),
    "sante": (
        "sante", "malade", "maladie", "maladies", "handicap", "handicape",
        "handicapee", "invalidite", "depression", "depressif", "cancer",
        "medicament", "medicaments", "traitement medical", "problemes de sante",
        "etat de sante", "arret maladie", "arrets maladie", "dependance",
        "addiction", "alcool", "handicaps", "sida", "vih", "psychologique",
        "health", "health problems", "illness", "disease", "disability",
        "disabled", "medical condition", "medication", "sick leave", "mental health",
        "cancer", "diabetes", "diabetic", "hiv", "addiction", "alcohol",
    ),
}


def normaliser(texte: str) -> str:
    """Minuscules, sans accents, ponctuation et apostrophes remplacées par des espaces."""
    decompose = unicodedata.normalize("NFKD", texte.casefold())
    sans_accents = "".join(c for c in decompose if not unicodedata.combining(c))
    sans_ponctuation = re.sub(r"[^a-z0-9]+", " ", sans_accents)
    return " ".join(sans_ponctuation.split())


def _compile(marqueurs: Iterable[str]) -> re.Pattern[str]:
    alternatives = sorted({normaliser(m) for m in marqueurs}, key=len, reverse=True)
    return re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(a) for a in alternatives) + r")(?![a-z0-9])")


_MOTIF_LEXIQUE = _compile(m for ms in MARQUEURS_PAR_THEME.values() for m in ms)

# Motifs regex complémentaires (formulations non couvertes par un simple lexique).
_MOTIFS_REGEX: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bquel age\b"),
    re.compile(r"\bavez vous (?:des |de )?(?:enfants?|bebes?)\b"),
    re.compile(r"\b(?:etes|es) (?:vous|tu) (?:marie|mariee|enceinte|celibataire|en couple)\b"),
    re.compile(r"\b(?:combien|quel nombre) d enfants\b"),
    re.compile(r"\bde quelle (?:origine|religion|nationalite)\b"),
    re.compile(r"\bquelle est votre (?:religion|origine|nationalite|situation familiale)\b"),
    re.compile(r"\bproblemes? de sante\b"),
    re.compile(r"\bhow old\b"),
    re.compile(r"\bare you (?:married|pregnant|single|disabled|religious)\b"),
    re.compile(r"\bdo you have (?:any )?(?:kids|children|health|medical)\b"),
    re.compile(r"\bwhat(?: is|s) your (?:age|religion|ethnicity|origin|nationality|marital status)\b"),
)


def est_sensible(texte_question: str) -> bool:
    """Vrai si la question touche à un thème interdit (exigence 11.7)."""
    if not texte_question:
        return False
    norm = normaliser(texte_question)
    if _MOTIF_LEXIQUE.search(norm):
        return True
    return any(m.search(norm) for m in _MOTIFS_REGEX)


def filtrer_questions(questions: Iterable[str]) -> tuple[list[str], list[str]]:
    """Sépare les questions conservées et écartées (exigence 11.10).

    Les questions sensibles sont abandonnées sans aucun remplacement.
    """
    gardees: list[str] = []
    ecartees: list[str] = []
    for q in questions:
        (ecartees if est_sensible(q) else gardees).append(q)
    return gardees, ecartees
