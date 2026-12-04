"""Extracteur d'offre (exigences 1.1, 1.4, 1.5, 1.6, 20.4).

Évolution de conception (tâche 5.5) : chaque critère porte un ``code`` machine optionnel
(management, wms, securite, anglais, francais, disponibilite, formation, autre) qui permet
à l'EvaluateurCriteres d'identifier le management, le français et la formation.

Transforme le texte d'une annonce en critères proposés ``{criteres: [{libelle, niveau,
description, code}]}`` via ``LLMClient.complete_structured``. Le texte est rejeté avant tout appel
LLM s'il est vide ou inexploitable (``OffreInexploitableError`` -> HTTP 400). Une seule relance
est faite si la sortie ne respecte pas le schéma ; ensuite ``ExtractionOffreEchecError``.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field, ValidationError

from app.models.enums import CodeCritere, NiveauCritere
from app.models.schema_strict import SchemaStrictMixin
from app.services.detecteur_injection import envelopper, instruction_systeme
from app.services.llm_client import LLMClient

BALISE_ANNONCE = "annonce_text"
LONGUEUR_MIN_CARACTERES = 20
MOTS_MIN = 4
LONGUEUR_MAX_CARACTERES = 30_000


class OffreInexploitableError(ValueError):
    """Annonce vide ou inexploitable, détectée avant appel LLM (HTTP 400, exigence 1.4)."""

    status_code = 400


class ExtractionOffreEchecError(Exception):
    """Sortie LLM invalide après la relance unique (exigence 1.6, 20.4)."""


class CritereExtrait(SchemaStrictMixin):
    libelle: str = Field(min_length=1)
    niveau: NiveauCritere
    description: str = ""
    code: CodeCritere | None = None  # code machine optionnel (tâche 5.5)


class OffreExtraite(SchemaStrictMixin):
    titre: str | None = None  # intitulé court du poste (repli déterministe si absent)
    reference: str | None = None  # référence de l'annonce (ex. ORV-LOG-2611) si présente
    criteres: list[CritereExtrait] = Field(min_length=1)


# --------------------------------------------------------------------------- repli déterministe
TITRE_MAX_CARACTERES = 80
_RE_REFERENCE = re.compile(r"\b[A-Z]{2,5}-[A-Z]{2,5}-\d{3,6}\b")
_RE_HF = re.compile(r"\b[HF]\s*/\s*[FH]\b", re.IGNORECASE)
_RE_ENTETE_GROUPE = re.compile(r"^\s*groupe\b", re.IGNORECASE)
_TITRES_VIDES = {"", "offre sans titre", "sans titre", "null", "none"}


def deriver_reference(texte: str | None) -> str | None:
    """Première référence du type ``ORV-LOG-2611`` trouvée dans l'annonce, sinon ``None``."""
    m = _RE_REFERENCE.search(texte or "")
    return m.group(0) if m else None


def _nettoyer_titre(ligne: str) -> str:
    t = _RE_REFERENCE.sub("", ligne)
    t = re.sub(r"\(\s*(?:r[ée]f\.?\s*:?\s*)?\)", "", t, flags=re.IGNORECASE)  # parenthèses vidées
    t = re.sub(r"^[\s\-–—•*#·]+", "", t)
    t = re.sub(r"\s+", " ", t).strip(" \t-–—·:;,")
    if len(t) > TITRE_MAX_CARACTERES:
        coupe = t[:TITRE_MAX_CARACTERES].rsplit(" ", 1)[0]
        t = (coupe or t[:TITRE_MAX_CARACTERES]).rstrip(" ,;:-–—")
    return t


def deriver_titre(texte: str | None) -> str | None:
    """Titre déterministe : ligne « H/F » (hors en-tête « GROUPE … »), sinon première ligne courte."""
    lignes = [ligne.strip() for ligne in (texte or "").splitlines() if ligne.strip()]
    candidates = [
        ligne
        for ligne in lignes
        if not _RE_ENTETE_GROUPE.match(ligne) and sum(c.isalpha() for c in ligne) >= 3
    ]
    for ligne in candidates:
        if _RE_HF.search(ligne) and len(ligne) <= 120:
            t = _nettoyer_titre(ligne)
            if t:
                return t
    for ligne in candidates:
        if len(ligne) <= TITRE_MAX_CARACTERES:
            t = _nettoyer_titre(ligne)
            if t:
                return t
    if candidates:  # ligne unique et longue : première phrase, tronquée proprement
        phrase = re.split(r"(?<=[.!?])\s", candidates[0], maxsplit=1)[0].rstrip(".")
        return _nettoyer_titre(phrase) or None
    return None


def _titre_exploitable(titre: str | None) -> str | None:
    t = re.sub(r"\s+", " ", titre or "").strip()
    if t.casefold() in _TITRES_VIDES:
        return None
    return t[:120]


_PROMPT = """Tu analyses une fiche de poste (annonce) pour proposer des critères de présélection \
à un recruteur. Réponds uniquement par un objet JSON {{"titre", "reference", "criteres": [{{"libelle", \
"niveau", "description", "code"}}]}}.

Règles :
- "titre" est l'intitulé court du poste (ex. « Responsable d'entrepôt logistique (H/F) »), sans \
nom de groupe, lieu ni contrat ; "reference" est la référence de l'annonce si elle figure dans \
le texte (ex. ORV-LOG-2611), sinon null.
- "code" est un code machine : "management" (management hiérarchique d'équipes), "wms" (maîtrise \
d'un WMS), "securite" (sécurité/CACES), "anglais", "francais" (maîtrise du français), \
"disponibilite" (horaires/disponibilité), "formation" (diplôme/niveau d'études) ou "autre". \
Utilise null si aucun code ne convient ; chaque code est utilisé au plus une fois.
- "niveau" vaut exactement "eliminatoire", "important" ou "apprecie".
- Un critère par exigence distincte de l'annonce ; "libelle" court, "description" précise et \
reprenant les seuils chiffrés de l'annonce (années, taille d'équipe, niveau de langue, diplôme).
- N'invente aucune exigence absente de l'annonce. Ne produis aucun critère portant sur l'âge, \
le genre, la nationalité, la situation familiale, la santé ou l'origine.
- Niveaux : "eliminatoire" pour les exigences indispensables (ex. management hiérarchique \
d'équipes de grande taille avec l'ancienneté requise, maîtrise d'un WMS, maîtrise du français) ; \
"important" pour les exigences fortes mais non bloquantes (ex. anglais professionnel, formation \
Bac+3, disponibilité en horaires décalés) ; "apprecie" pour les atouts (ex. sécurité/CACES).
- La sécurité (culture sécurité, prévention, CACES) forme UN SEUL critère de code "securite", de \
niveau "apprecie" sauf si l'annonce le déclare indispensable ou obligatoire ; ne crée pas de critère \
séparé pour le CACES. Une exigence « démontrée », « souhaitée » ou « appréciée » n'est jamais \
"eliminatoire". Un diplôme assorti de « ou expérience équivalente » est "important", jamais "eliminatoire". \
Le français est "eliminatoire" s'il est indiqué indispensable ou requis.
- Si le recruteur a indiqué explicitement la priorité d'un critère, respecte-la.

{instruction}

{donnee}
"""


def _verifier_exploitable(texte: str | None) -> str:
    if texte is None or not texte.strip():
        raise OffreInexploitableError("L'annonce est vide.")
    t = texte.strip()
    lettres = sum(c.isalpha() for c in t)
    mots = re.findall(r"[^\W\d_]{2,}", t)
    if len(t) < LONGUEUR_MIN_CARACTERES or lettres < LONGUEUR_MIN_CARACTERES // 2 or len(mots) < MOTS_MIN:
        raise OffreInexploitableError("L'annonce est inexploitable (texte trop court ou sans contenu).")
    return t[:LONGUEUR_MAX_CARACTERES]


class ExtracteurOffre:
    def __init__(self, client: LLMClient) -> None:
        self._client = client

    @staticmethod
    def construire_prompt(texte_annonce: str) -> str:
        return _PROMPT.format(
            instruction=instruction_systeme(BALISE_ANNONCE),
            donnee=envelopper(texte_annonce, BALISE_ANNONCE),
        )

    @staticmethod
    def _completer(offre: OffreExtraite, texte: str) -> OffreExtraite:
        """Titre et référence : valeur du LLM si exploitable, sinon repli déterministe."""
        titre = _titre_exploitable(offre.titre) or deriver_titre(texte)
        ref = (offre.reference or "").strip()
        reference = ref if ref and ref in texte else deriver_reference(texte)
        return offre.model_copy(update={"titre": titre, "reference": reference})

    async def extract(self, texte_annonce: str) -> OffreExtraite:
        texte = _verifier_exploitable(texte_annonce)
        prompt = self.construire_prompt(texte)
        dernier: Exception | None = None
        for _ in range(2):  # un appel + une relance sur sortie invalide
            try:
                brut = await self._client.complete_structured(prompt, OffreExtraite)
                return self._completer(OffreExtraite.model_validate(brut), texte)
            except ValidationError as exc:
                dernier = exc
        raise ExtractionOffreEchecError(
            "Extraction des critères impossible : sortie du LLM invalide après relance."
        ) from dernier
