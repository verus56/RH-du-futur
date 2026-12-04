"""Extracteur_CV : texte anonymisé -> ``ProfilStructure`` via le LLMClient (exigences 3.x, 13.3, 20.4).

Principes :
- le texte transmis est le Texte_Anonymisé, neutralisé puis enveloppé en donnée délimitée ;
- une relance unique en cas de réponse invalide, puis ``a_traiter_manuellement`` + Alerte ;
- chaque citation est vérifiée contre le texte transmis ; une donnée dont la citation
  n'est pas vérifiable est retirée du profil (et une Alerte ``citation_rejetee`` est créée) ;
- l'interruption de carrière est stockée comme donnée neutre (durée + citation).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Literal

from app.models.schemas import Alerte, ItemAvecCitation, ProfilStructure
from app.services import verificateur_citations
from app.services.detecteur_injection import neutraliser, securiser
from app.services.llm_client import LLMApiKeyMissingError, LLMClient

logger = logging.getLogger(__name__)

TIMEOUT_CV_S = 30.0  # traitement CV (design, section 11)
MAX_TENTATIVES = 2  # un appel + une relance unique (exigence 20.4)

PROMPT_EXTRACTION = """\
TÂCHE / TASK
Extrais un profil structuré (JSON conforme au schéma fourni) à partir du CV ci-dessous.
Extract a structured profile (JSON matching the provided schema) from the CV below.
Le CV peut être en français ou en anglais ; le profil produit est identique dans les deux cas
(clés et valeurs normalisées en français/chiffres), sans traduire les citations.
The CV may be in French or English; the resulting profile has the same shape either way,
and quotes stay in the CV's original language.

RÈGLES / RULES
1. Citation : chaque donnée (expérience, outil, langue, certification, formation,
   interruption de carrière) porte une `citation` = extrait COPIÉ MOT POUR MOT du CV
   (court, contigu, sans reformulation). N'invente rien ; si une donnée n'est pas présente
   dans le CV, ne la produis pas.
   Every item carries a `citation`: a short verbatim excerpt copied from the CV. Never invent.
   Pour les outils, certifications et langues, la citation est un fragment CONTIGU du CV
   (ex. « Excel avancé » seul, ou la ligne entière) ; ne reconstruis jamais une paire
   « Libellé : valeur » en retirant des mots du milieu (« Systèmes : Excel avancé » alors que le
   CV écrit « Systèmes : SAP EWM, Excel avancé, Power BI » est interdit).
   For tools, certifications and languages the quote is one contiguous fragment, never a
   rewritten "Label: value" pair with words skipped in between.
2. Expériences : `duree_mois` est un entier en MOIS (ex. « 3 ans » / "3 years" -> 36 ;
   « 2 ans et 6 mois » -> 30). `taille_equipe` est un ENTIER (nombre de personnes encadrées),
   ou null si elle n'est pas indiquée. `est_encadrement_hierarchique` vaut true seulement si le
   candidat encadre hiérarchiquement une équipe (responsabilité managériale directe).
3. Langues : une entrée par langue avec le niveau déclaré dans `valeur`
   (ex. « Français B1 », « Anglais C1 », « Espagnol courant »). Le niveau doit être celui
   écrit dans le CV, quelle que soit la langue de rédaction du CV. N'infère aucun niveau.
   Languages: one entry per language including the declared level (e.g. "Français B1").
4. Interruption de carrière : si le CV montre une période sans activité, renseigne
   `interruption_carriere` avec sa durée en mois (null si inconnue) et sa citation, sans
   aucune interprétation, jugement ni cause supposée. Sinon, null.
   Career break: record duration and quote only, neutrally, with no interpretation.
5. EXCLUS : n'extrais ni ne reproduis jamais l'âge ou la date de naissance, le genre, la photo,
   la nationalité, le nom ou les coordonnées du candidat. Ignore les marqueurs [MASQUÉ].
   Never extract age, gender, photo, nationality, or the candidate's name.
6. Outils : logiciels/systèmes cités (ex. WMS, SAP EWM, Excel). Certifications : ex. CACES.
   Formation : le diplôme principal, ou null.
7. EXHAUSTIVITÉ : remplis TOUTES les rubriques. Une entrée `experiences` par poste listé dans
   le CV (même court ou ancien), de la section expérience professionnelle ; un poste = un
   intitulé + une période. Ne laisse `experiences`, `langues` ou `outils` vides que si le CV
   n'en mentionne réellement aucun. `poste` = intitulé du poste tel qu'écrit dans le CV ;
   `citation` d'une expérience = la ligne d'intitulé du poste, copiée telle quelle.
   Calcule `duree_mois` d'après les dates (ex. « 2014 à 2018 » = 48 ; « depuis 2020 » ou
   « à aujourd'hui » : compte jusqu'à la date du jour indiquée plus bas).
   Un poste où le candidat dirige, encadre ou manage des personnes (ex. « direction d'un
   site de 40 collaborateurs », « encadrement de 12 opérateurs », "managed a team of 20")
   a `est_encadrement_hierarchique` = true et `taille_equipe` = le nombre indiqué. Piloter
   des prestataires, un projet ou des flux sans équipe rattachée n'est PAS un encadrement
   hiérarchique. Les marqueurs [MASQUÉ] sont des données retirées volontairement : ignore-les, ils
   n'empêchent pas d'extraire le reste.
   Ne duplique jamais un poste. Toute citation tient sur une seule ligne du CV.
   Be exhaustive: one `experiences` entry per job in the CV, languages and tools included.
"""


@dataclass
class ResultatExtractionCV:
    statut_traitement: Literal["ok", "a_traiter_manuellement"]
    profil: ProfilStructure | None = None
    alertes: list[Alerte] = field(default_factory=list)


def construire_prompt(texte_enveloppe: str, instruction_systeme: str) -> str:
    from datetime import date

    return (
        f"{instruction_systeme}\n\n{PROMPT_EXTRACTION}\n"
        f"DATE DU JOUR : {date.today().isoformat()}\n\nCV :\n{texte_enveloppe}\n"
    )


def _ok(citation: str, source: str) -> bool:
    return verificateur_citations.verifie(citation, source)


def reparer_citation(item: ItemAvecCitation, texte_source: str) -> ItemAvecCitation | None:
    """Réparation déterministe d'une citation non contiguë (ex. « Systèmes : Excel avancé »).

    Si la valeur de la donnée (nom d'outil, de certification, de langue) figure telle quelle
    dans le texte source, la citation devient cette valeur (fragment verbatim contigu) et la
    donnée est conservée. Si la valeur est absente, c'est une hallucination : ``None`` (écartée).
    Aucun appel LLM ; la nouvelle citation est vérifiée contre le texte source.
    """
    valeur = (item.valeur or "").strip()
    if len(valeur) < 2 or not _ok(valeur, texte_source):
        return None
    return item.model_copy(update={"citation": valeur})


def verifier_citations_profil(
    profil: ProfilStructure, texte_source: str
) -> tuple[ProfilStructure, list[Alerte]]:
    """Retire toute donnée dont la citation est introuvable dans ``texte_source``."""
    alertes: list[Alerte] = []

    def rejet(categorie: str, citation: str) -> None:
        alertes.append(
            Alerte(
                type="citation_rejetee",
                message=f"Citation non vérifiable dans le CV ({categorie}) : donnée écartée.",
                extrait=(citation or "")[:200] or None,
            )
        )

    def filtre_items(categorie: str, items: list[ItemAvecCitation]) -> list[ItemAvecCitation]:
        gardes = []
        for it in items:
            if _ok(it.citation, texte_source):
                gardes.append(it)
                continue
            reparee = reparer_citation(it, texte_source)
            if reparee is not None:
                gardes.append(reparee)  # donnée présente dans le CV : conservée, sans alerte
            else:
                rejet(categorie, it.citation)
        return gardes

    experiences = []
    for exp in profil.experiences:
        if _ok(exp.citation, texte_source):
            experiences.append(exp)
        else:
            rejet("experience", exp.citation)

    formation = profil.formation
    if formation is not None and not _ok(formation.citation, texte_source):
        rejet("formation", formation.citation)
        formation = None

    interruption = profil.interruption_carriere
    if interruption is not None and not _ok(interruption.citation, texte_source):
        rejet("interruption_carriere", interruption.citation)
        interruption = None

    propre = ProfilStructure(
        experiences=experiences,
        outils=filtre_items("outil", profil.outils),
        langues=filtre_items("langue", profil.langues),
        certifications=filtre_items("certification", profil.certifications),
        formation=formation,
        interruption_carriere=interruption,
    )
    return propre, alertes


async def extract(
    texte_anonymise: str, llm: LLMClient, timeout: float = TIMEOUT_CV_S
) -> ResultatExtractionCV:
    """Extrait le profil. ``LLMApiKeyMissingError`` est propagée (mode dégradé, exigence 16.9)."""
    donnees = securiser(texte_anonymise)
    alertes: list[Alerte] = list(donnees.alertes)
    prompt = construire_prompt(donnees.texte_enveloppe, donnees.instruction_systeme)
    # Source de vérification : le texte réellement transmis (passages injectés retirés).
    texte_source = neutraliser(texte_anonymise).texte

    profil: ProfilStructure | None = None
    derniere: str = ""
    for _ in range(MAX_TENTATIVES):
        try:
            brut = await llm.complete_structured(prompt, ProfilStructure, timeout=timeout)
            profil = ProfilStructure.model_validate(brut)
            break
        except LLMApiKeyMissingError:
            raise
        except Exception as exc:  # schéma invalide, réseau, timeout
            derniere = type(exc).__name__
            logger.warning("Extraction CV : réponse invalide (%s)", derniere)

    if profil is None:
        alertes.append(
            Alerte(
                type="extraction_echec",
                message="Extraction du profil impossible après une relance : à traiter manuellement.",
                extrait=derniere or None,
            )
        )
        return ResultatExtractionCV("a_traiter_manuellement", None, alertes)

    profil, rejets = verifier_citations_profil(profil, texte_source)
    alertes.extend(rejets)
    return ResultatExtractionCV("ok", profil, alertes)
