"""Vérificateur de citations.

Une citation n'est acceptée que si elle apparaît (après normalisation) dans le
texte source fourni, qui doit être le texte anonymisé (exigences 4.3, 4.4, 15.1).
"""

import re
import unicodedata

_APOSTROPHES = str.maketrans(
    {
        "\u2019": "'",  # ’
        "\u2018": "'",  # ‘
        "\u201b": "'",  # ‛
        "\u02bc": "'",  # ʼ
        "\u2032": "'",  # ′
        "\u00b4": "'",  # ´
        "\u0060": "'",  # `
    }
)
_ESPACES = re.compile(r"\s+")


def normalise(texte: str) -> str:
    """Espaces (y compris insécables) réduits, casse abaissée, apostrophes unifiées."""
    texte = unicodedata.normalize("NFKC", texte or "")
    texte = texte.translate(_APOSTROPHES)
    texte = _ESPACES.sub(" ", texte)  # \s couvre aussi les espaces Unicode
    return texte.strip().lower()


# Ponctuation tolérée par la comparaison souple : guillemets, ponctuation courante, tirets,
# parenthèses. Tout autre caractère (chiffre, lettre, « # », « [ », « ] »...) reste significatif.
_PONCTUATION_TOLEREE = re.compile(r"[\"'«»“”„‟‘’`´.,;:!?()\-–—…]+")
_ELLIPSE = re.compile(r"…|\.{3,}")
_BORDS_ELLIPSE = re.compile(r"^(?:\s|…|\.{3,}|\[\s*(?:…|\.{3})\s*\])+|(?:\s|…|\.{3,}|\[\s*(?:…|\.{3})\s*\])+$")


def _cle_souple(texte: str) -> str:
    texte = normalise(texte)
    texte = _PONCTUATION_TOLEREE.sub(" ", texte)
    return _ESPACES.sub(" ", texte).strip()


def verifie(citation: str, texte_source: str) -> bool:
    """True si la citation figure dans le texte source.

    1. Comparaison stricte après normalisation (espaces, casse, apostrophes).
    2. À défaut, comparaison souple : la citation ne diffère du source que par la ponctuation,
       les guillemets ou une ellipse en début/fin (troncature). Une ellipse INTERNE (« … » ou
       « ... » entre deux fragments) est toujours refusée : elle pourrait relier des passages
       éloignés. La citation reste un fragment contigu du texte source.
    """
    cible = normalise(citation)
    if not cible:
        return False
    if cible in normalise(texte_source):
        return True
    sans_bords = _BORDS_ELLIPSE.sub("", citation or "")
    if _ELLIPSE.search(sans_bords):
        return False
    souple = _cle_souple(sans_bords)
    if not souple:
        return False
    return f" {souple} " in f" {_cle_souple(texte_source)} "
