"""Anonymiseur : produit le Texte_Anonymisé à partir du texte original d'un CV.

Fonction pure, déterministe et idempotente. Masquage « au mieux » (non garanti
exhaustif) du nom (ligne d'en-tête), des e-mails, téléphones, URLs, âge / date de
naissance, genre / civilités et nationalité par le jeton stable ``[MASQUÉ]``.

Les informations utiles à l'évaluation (années d'expérience, tailles d'équipe,
dates de poste, outils, niveaux de langue) ne sont pas masquées.
Le texte original est conservé séparément ; seul le texte retourné ici est
transmis au LLM (exigences 3.7, 3.8, 15.1).
"""

from __future__ import annotations

import re
from typing import Any, Mapping

MASK = "[MASQUÉ]"

_FLAGS = re.IGNORECASE | re.UNICODE

# --- Coordonnées -----------------------------------------------------------
_EMAIL = re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+", re.UNICODE)

_URL = re.compile(
    r"(?:https?://|www\.)[^\s<>()\[\]\"']+"
    r"|\b(?:[\w\-]+\.)?(?:linkedin|github|gitlab|xing|viadeo|facebook|instagram|twitter)\.com/[^\s<>()\[\]\"']+"
    r"|\b(?:x\.com|t\.me)/[^\s<>()\[\]\"']+",
    _FLAGS,
)

_PHONE_INTL = re.compile(r"(?<![\w+])(?:\+|00)\d{1,3}[\s.\-]?(?:\(0\)[\s.\-]?)?\d(?:[\s.\-]?\d{2,3}){3,4}(?!\d)")
_PHONE_FR = re.compile(r"(?<![\w+])0[1-9](?:[\s.\-]?\d{2}){4}(?!\d)")

# --- Âge / naissance -------------------------------------------------------
_SEP = r"[·|,;•(–—/]"
# « 38 ans », « 41 years old » isolés entre séparateurs (et non « 12 ans d'expérience »)
_AGE_STANDALONE = re.compile(
    rf"(^|{_SEP}|\s-\s)(\s*)(\d{{2}})(\s*(?:ans|an|years?\s+old|yrs?\s+old|y/o|yo))"
    rf"(?=\s*(?:$|{_SEP[:-1]}\)]|\s-\s))",
    re.IGNORECASE | re.MULTILINE,
)
_AGE_KEYWORD = re.compile(
    r"\b(?:âgée?|agée?|age|âge|aged)\s*(?:de|of|:)?\s*\d{2}\s*(?:ans|years?(?:\s+old)?|yrs?)?",
    _FLAGS,
)
_BIRTH = re.compile(
    r"\b(?:né(?:e)?s?(?:\(e\))?\s+(?:le|en|à)|date\s+de\s+naissance|naissance|born(?:\s+on|\s+in)?|d\.?o\.?b\.?|birth\s*date|date\s+of\s+birth)"
    r"\s*:?\s*(?:\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}|\d{1,2}\s+\w+\s+\d{4}|\w+\s+\d{1,2},?\s+\d{4}|(?:19|20)\d{2})"
    r"(?:\s+(?:à|a|in|at)\s+[A-ZÀ-Ý][\w\-]+)?",
    _FLAGS,
)

# --- Genre / civilités -----------------------------------------------------
_CIVILITE = re.compile(
    r"\b(?:Madame|Monsieur|Mademoiselle|Mme|Mlle|Mrs|Ms|Mr|Miss)\.?(?=\s|,|$)|\bM\.(?=\s+[A-ZÀ-Ý])",
)
_GENRE_FIELD = re.compile(
    r"\b(?:sexe|genre|gender|sex)\s*:\s*(?:homme|femme|masculin|féminin|feminin|male|female|man|woman|m|f|h)\b",
    _FLAGS,
)

# --- Nationalité -----------------------------------------------------------
_NATIONALITE_FIELD = re.compile(r"\b(?:nationalité|nationalite|nationality|citizenship)\s*:?\s*[^\n·|,;•]+", _FLAGS)
_NATIONALITE_DE = re.compile(r"\b(?:de\s+nationalité|of\s+\w+\s+nationality|citizen\s+of)\s+[^\n·|,;•.]+", _FLAGS)

# --- Nom (en-tête) ---------------------------------------------------------
_NAME_TOKEN = re.compile(r"^[A-ZÀ-ÝŒ][A-Za-zÀ-ÿŒœ'’\-]+$")
_HEADER_STOPWORDS = {
    "cv", "curriculum", "vitae", "resume", "résumé", "profil", "profile", "manager",
    "responsable", "directeur", "directrice", "ingénieur", "ingenieur", "chef", "cheffe",
    "consultant", "consultante", "adjoint", "adjointe", "warehouse", "logistique",
    "logistics", "supply", "chain", "contact", "experience", "expérience", "formation",
    "education", "skills", "compétences", "competences", "de", "du", "des", "et", "and",
}
_MAX_HEADER_LINES = 3
_HINT_KEYS = ("nom", "prenom", "prénom", "nom_complet", "name", "full_name", "first_name", "last_name")


def _looks_like_name(line: str) -> bool:
    s = line.strip()
    if not s or MASK in s or any(c.isdigit() for c in s) or "@" in s:
        return False
    tokens = s.split()
    if not 2 <= len(tokens) <= 4:
        return False
    if any(t.lower() in _HEADER_STOPWORDS for t in tokens):
        return False
    return all(_NAME_TOKEN.match(t) for t in tokens)


def _hint_names(hint: Mapping[str, Any] | None) -> list[str]:
    names: list[str] = []
    if not hint:
        return names
    for key in _HINT_KEYS:
        value = hint.get(key)
        values = value if isinstance(value, (list, tuple)) else [value]
        for v in values:
            if isinstance(v, str) and v.strip():
                names.append(v.strip())
    return names


def _name_tokens(names: list[str]) -> set[str]:
    tokens: set[str] = set()
    for n in names:
        tokens.add(n)
        for t in re.split(r"\s+", n):
            if len(t) >= 3:
                tokens.add(t)
    return tokens


def _ligne_nom(lines: list[str]) -> int | None:
    """Indice de la première ligne d'en-tête ressemblant à un nom (même règle partout)."""
    seen = 0
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        seen += 1
        if seen > _MAX_HEADER_LINES:
            break
        if _looks_like_name(line):
            return i
    return None


def _mask_header_name(text: str) -> tuple[str, list[str]]:
    """Masque la première ligne ressemblant à un nom ; retourne aussi ses mots."""
    lines = text.split("\n")
    i = _ligne_nom(lines)
    if i is None:
        return text, []
    line = lines[i]
    lead = line[: len(line) - len(line.lstrip())]
    trail = line[len(line.rstrip()):]
    words = line.split()
    lines[i] = f"{lead}{MASK}{trail}"
    return "\n".join(lines), words


def _casse_titre(mot: str) -> str:
    """« BENALI » -> « Benali » ; « JEAN-PIERRE » -> « Jean-Pierre » ; « D'ARC » -> « D'Arc »."""
    return re.sub(
        r"[^\-'’]+", lambda m: m.group(0)[:1].upper() + m.group(0)[1:].lower(), mot
    )


def extraire_nom(texte: str | None) -> str | None:
    """Nom d'affichage du candidat lu dans l'en-tête du CV (« Karim BENALI » -> « Karim Benali »).

    Même détection que le masquage de l'en-tête (``_ligne_nom``). Retourne ``None`` en cas
    de doute. Ce nom sert à l'affichage recruteur uniquement : il n'est jamais transmis au LLM.
    """
    if not texte:
        return None
    lines = texte.split("\n")
    i = _ligne_nom(lines)
    if i is None:
        return None
    return " ".join(_casse_titre(w) for w in lines[i].split())


_EXT_FICHIER = re.compile(r"\.(?:docx?|pdf|odt|rtf|txt)$", re.IGNORECASE)
_PREFIXE_CV = re.compile(
    r"^\s*(?:cv|curriculum(?:\s+vitae)?|resume|résumé)(?=[\s_.:\d-])[\s_.-]*\d*[\s_.:-]*",
    re.IGNORECASE,
)
_SUFFIXE_CV = re.compile(r"[\s_.-]+(?:d?cv|resume|résumé)$", re.IGNORECASE)


def nom_depuis_fichier(nom_fichier: str | None) -> str | None:
    """Repli d'affichage : nom de fichier nettoyé, jamais le nom brut.

    Retire l'extension, les underscores, un préfixe « CV 01 - » / « cv01_ » et un suffixe
    « -dcv », sépare « ThameurHamzaoui », puis met en casse de titre si le nom est tout en
    minuscules ou tout en majuscules. Ne retourne jamais une chaîne se terminant par une extension.
    """
    if not nom_fichier or not nom_fichier.strip():
        return None
    stem = _EXT_FICHIER.sub("", nom_fichier.strip())
    stem = stem.replace("_", " ")
    sans_prefixe = _PREFIXE_CV.sub("", stem).strip(" -_.")
    sans_suffixe = _SUFFIXE_CV.sub("", sans_prefixe).strip(" -_.")
    stem = sans_suffixe or sans_prefixe or stem.strip(" -_.")
    stem = re.sub(r"(?<=[a-zà-ÿ])(?=[A-ZÀ-Þ])", " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip()
    if not stem:
        return None
    if stem.islower() or stem.isupper():
        stem = " ".join(_casse_titre(w) for w in stem.split())
    return stem


def anonymize(texte_original: str, candidat_hint: Mapping[str, Any] | None = None) -> str:
    """Retourne le Texte_Anonymisé (fonction pure, idempotente).

    ``candidat_hint`` peut fournir des noms connus (clés ``nom``, ``prenom``,
    ``nom_complet``...) à masquer partout dans le texte, en plus de l'en-tête.
    """
    if not texte_original:
        return texte_original or ""

    text = texte_original

    # 0. E-mails en premier : l'adresse entière est masquée avant que le masquage des noms
    #    n'en remplace la partie locale (sinon « @domaine » resterait visible).
    text = _EMAIL.sub(MASK, text)

    # 1. Nom : ligne d'en-tête, puis occurrences des mêmes mots et des noms fournis.
    text, header_words = _mask_header_name(text)
    names = _name_tokens(_hint_names(candidat_hint) + [w for w in header_words if len(w) >= 3])
    for name in sorted(names, key=len, reverse=True):
        text = re.sub(rf"(?<![\w]){re.escape(name)}(?![\w])", MASK, text, flags=_FLAGS)

    # 2. Coordonnées.
    text = _URL.sub(MASK, text)
    text = _PHONE_INTL.sub(MASK, text)
    text = _PHONE_FR.sub(MASK, text)

    # 3. Âge / date de naissance.
    text = _BIRTH.sub(MASK, text)
    text = _AGE_KEYWORD.sub(MASK, text)
    text = _AGE_STANDALONE.sub(lambda m: f"{m.group(1)}{m.group(2)}{MASK}", text)

    # 4. Genre / civilités.
    text = _GENRE_FIELD.sub(MASK, text)
    text = _CIVILITE.sub(MASK, text)

    # 5. Nationalité.
    text = _NATIONALITE_FIELD.sub(MASK, text)
    text = _NATIONALITE_DE.sub(MASK, text)

    return text
