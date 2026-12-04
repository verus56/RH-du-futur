"""EvaluateurCriteres : statuts de critères par candidat (exigences 4.1-4.5, 4.7, 4.8, 13.7).

Évolution de conception (tâche 5.5) : les critères portent un ``code`` machine optionnel
(``CodeCritere``) car l'extracteur d'offre ne fournissait aucun identifiant stable. Il sert à :
- ``management`` : statut calculé par ``MoteurRegles.calcule_statut_management`` (source="calcule") ;
- ``francais`` : positionne ``est_francais`` pour la protection linguistique (règle 6.1) ;
- ``formation`` : applique l'équivalence par expérience logistique (règle 6.2), les mois étant
  calculés de façon déterministe à partir du profil (mots-clés sur l'intitulé de poste).
Sans code ``management``, tous les critères passent par le LLM et une Alerte
« management non identifié » est émise ; aucune exception n'est levée.

Les autres critères sont évalués par un seul appel ``complete_structured``. Le CV (texte
anonymisé) est envoyé comme donnée délimitée. Toute citation est vérifiée contre ce texte :
rejet => statut ``inconnu`` + Alerte ``citation_rejetee``. Absence d'information => ``inconnu``.
Les alertes d'injection sont déjà produites à l'extraction du CV et ne sont pas dupliquées ici.
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from app.models.enums import CodeCritere, StatutCritere
from app.models.schema_strict import SchemaStrictMixin
from app.models.schemas import Alerte, ExperienceProfil, ProfilStructure, StatutCritereResultat
from app.services import moteur_regles, verificateur_citations
from app.services.detecteur_injection import neutraliser, securiser
from app.services.llm_client import LLMApiKeyMissingError, LLMClient
from app.services.moteur_regles import StatutCritereAvecNiveau

logger = logging.getLogger(__name__)

TIMEOUT_EVAL_S = 30.0
MAX_TENTATIVES = 2  # un appel + une relance unique

_MOTS_CLES_LOGISTIQUE = (
    "logisti", "entrepot", "warehouse", "supply chain", "magasin", "cariste", "preparateur",
    "stock", "expedition", "reception", "plateforme", "distribution", "transport",
)


class StatutLLM(BaseModel):
    critere_id: str
    statut: StatutCritere
    citation: str | None = None
    explication: str | None = None


class EvaluationLLM(SchemaStrictMixin):
    evaluations: list[StatutLLM]


@dataclass
class ResultatEvaluation:
    statuts: list[StatutCritereResultat] = field(default_factory=list)
    entrees_moteur: dict[str, StatutCritereAvecNiveau] = field(default_factory=dict)
    alertes: list[Alerte] = field(default_factory=list)


_PROMPT = """\
TÂCHE / TASK
Pour CHAQUE critère de la liste, indique si le candidat le remplit d'après le CV délimité \
ci-dessous. Réponds par un objet JSON {{"evaluations": [{{"critere_id", "statut", "citation", \
"explication"}}]}}, une entrée par critère, avec le "critere_id" exact fourni.

RÈGLES
1. "statut" vaut "rempli", "partiel", "non_rempli" ou "inconnu".
2. "citation" : extrait COPIÉ MOT POUR MOT du CV qui justifie le statut. Obligatoire pour tout \
statut autre que "inconnu". N'invente jamais de citation. La citation est UN SEUL passage \
contigu, pris dans une seule ligne du CV : ne colle jamais plusieurs passages (pas de « ; », \
« ... » ni de reformulation). Pour "non_rempli", cite le passage qui le montre (ex. la ligne \
listant les outils utilisés quand aucun WMS n'y figure).
3. Si le CV ne contient pas l'information, réponds "inconnu" (citation null). N'utilise \
"non_rempli" que si le CV établit explicitement que le critère n'est pas rempli.
4. Critère de langue française : évalue-le d'après le niveau de français DÉCLARÉ (ex. \
« Français B1 », "French: B1"), quelle que soit la langue de rédaction du CV. Un CV en anglais \
n'est jamais une preuve d'un niveau de français insuffisant. Le niveau d'une AUTRE langue \
(anglais, espagnol...) ne dit rien du français : ne le cite jamais pour ce critère.
   a. Si le CV est RÉDIGÉ EN FRANÇAIS et décrit un parcours (études, emplois) en France ou en \
contexte francophone, c'est une preuve suffisante : statut "rempli", avec pour citation un \
extrait mot pour mot en français (ex. un diplôme ou un intitulé de poste), même sans niveau déclaré. \
C'est le cas même si la ligne « Langues » ne mentionne que l'anglais ou un niveau scolaire \
d'une autre langue : l'absence du français dans les langues listées d'un CV rédigé en français \
signifie que c'est la langue maternelle, jamais un niveau partiel.
   b. Si le CV n'est PAS rédigé en français : statut selon le niveau déclaré (B1 ou intermédiaire = \
"partiel", C1/C2/courant/natif = "rempli") ; sans niveau déclaré, "inconnu". Jamais "non_rempli" \
par défaut.
5. N'utilise ni âge, genre, nationalité, nom ou situation personnelle. "explication" : une phrase.

CRITÈRES (JSON) :
{criteres}

LANGUES DÉCLARÉES (extraites du profil) :
{langues}

{instruction}

{donnee}
"""


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def _code(critere: Any) -> str | None:
    code = getattr(critere, "code", None)
    if code is None:
        return None
    return str(getattr(code, "value", code))


def est_poste_logistique(poste: str) -> bool:
    p = _fold(poste)
    return any(k in p for k in _MOTS_CLES_LOGISTIQUE)


def mois_experience_logistique(profil: ProfilStructure | None) -> int:
    """Somme déterministe des durées des postes dont l'intitulé relève de la logistique."""
    if profil is None:
        return 0
    return sum(e.duree_mois for e in profil.experiences if est_poste_logistique(e.poste))


def _citation_management(profil: ProfilStructure | None) -> str | None:
    if profil is None:
        return None
    for e in profil.experiences:
        if e.est_encadrement_hierarchique:
            return e.citation
    return None


def _citation_logistique(profil: ProfilStructure | None) -> str | None:
    if profil is None:
        return None
    exps: list[ExperienceProfil] = [e for e in profil.experiences if est_poste_logistique(e.poste)]
    return exps[0].citation if exps else None


def _motif_management(profil: ProfilStructure | None, statut: StatutCritere) -> str:
    """Précision factuelle (sans citation) pour le motif quand le management est « non rempli »."""
    if profil is None or statut != StatutCritere.NON_REMPLI:
        return ""
    if not any(e.est_encadrement_hierarchique for e in profil.experiences):
        return "absence de management hiérarchique d'équipe dans le CV"
    return "encadrement hiérarchique insuffisant : équipes de moins de 10 personnes ou moins de 2 ans"


# Critères à preuve lexicale : la citation doit contenir au moins un de ces mots-clés (sinon le
# statut passe à « inconnu »). Ex. une citation sur la taille d'une équipe ne prouve pas la sécurité.
MOTS_CLES_PAR_CODE: dict[str, tuple[str, ...]] = {
    CodeCritere.SECURITE.value: (
        "sécurité", "securite", "sst", "caces", "accident", "prévention", "prevention",
        "risque", "habilitation",
    ),
    CodeCritere.FORMATION.value: (
        "diplôme", "diplome", "licence", "master", "bts", "bac", "ingénieur", "ingenieur",
        "bachelor", "formation", "dut", "école", "ecole", "université", "universite", "certification",
    ),
}


def _cite_le_critere(citation: str, code: str) -> bool:
    """Vrai si la citation contient (au début d'un mot, sans accent ni casse) un mot-clé du critère."""
    cible = _fold(citation)
    # Mot entier, au singulier ou au pluriel (« accident » matche « accidents », « dut » ne matche pas « dutch »).
    return any(re.search(r"\b" + re.escape(_fold(mot)) + r"s?\b", cible) for mot in MOTS_CLES_PAR_CODE[code])


async def _appel_llm(prompt: str, llm: LLMClient, timeout: float) -> EvaluationLLM | None:
    for _ in range(MAX_TENTATIVES):
        try:
            brut = await llm.complete_structured(prompt, EvaluationLLM, timeout=timeout)
            return EvaluationLLM.model_validate(brut)
        except LLMApiKeyMissingError:
            raise
        except Exception as exc:  # schéma invalide, réseau, timeout
            logger.warning("Évaluation des critères : réponse invalide (%s)", type(exc).__name__)
    return None


async def evaluer(
    criteres: list[Any],
    texte_anonymise: str,
    profil: ProfilStructure | None,
    llm: LLMClient,
    timeout: float = TIMEOUT_EVAL_S,
) -> ResultatEvaluation:
    """Évalue les critères (objets exposant id, libelle, niveau, description, code optionnel)."""
    res = ResultatEvaluation()
    if not criteres:
        return res

    manag = [c for c in criteres if _code(c) == CodeCritere.MANAGEMENT.value]
    autres = [c for c in criteres if c not in manag]
    if not manag:
        res.alertes.append(
            Alerte(
                type="management_non_identifie",
                message="Management non identifié parmi les critères : évalué par le LLM, sans calcul.",
            )
        )

    resultats: dict[UUID, StatutCritereResultat] = {}

    # 1. Management : calcul pur, sans LLM
    for c in manag:
        if profil is None:
            statut = StatutCritere.INCONNU
        else:
            statut = moteur_regles.calcule_statut_management(profil)
        resultats[c.id] = StatutCritereResultat(
            critere_id=c.id,
            statut=statut,
            source="calcule",
            citation=_citation_management(profil) if statut != StatutCritere.INCONNU else None,
            explication="Statut calculé par le moteur de règles à partir des durées et tailles d'équipe.",
        )

    # 2. Autres critères : un seul appel LLM
    texte_source = neutraliser(texte_anonymise).texte  # texte réellement transmis
    sortie: EvaluationLLM | None = None
    if autres:
        donnees = securiser(texte_anonymise)
        langues = [i.valeur for i in profil.langues] if profil else []
        prompt = _PROMPT.format(
            criteres=json.dumps(
                [
                    {
                        "critere_id": str(c.id),
                        "libelle": c.libelle,
                        "description": getattr(c, "description", ""),
                        "code": _code(c),
                    }
                    for c in autres
                ],
                ensure_ascii=False,
            ),
            langues=json.dumps(langues, ensure_ascii=False),
            instruction=donnees.instruction_systeme,
            donnee=donnees.texte_enveloppe,
        )
        sortie = await _appel_llm(prompt, llm, timeout)
        if sortie is None:
            res.alertes.append(
                Alerte(
                    type="evaluation_echec",
                    message="Évaluation LLM des critères impossible après une relance : statuts inconnus.",
                )
            )

    par_id: dict[str, StatutLLM] = {}
    for ev in sortie.evaluations if sortie else []:
        par_id.setdefault(ev.critere_id.strip(), ev)

    mois_log = mois_experience_logistique(profil)
    for c in autres:
        ev = par_id.get(str(c.id))
        statut, citation, explication = StatutCritere.INCONNU, None, None
        if ev is not None:
            explication = ev.explication
            if ev.statut == StatutCritere.INCONNU:
                pass
            elif ev.citation and verificateur_citations.verifie(ev.citation, texte_source):
                code = _code(c)
                if code in MOTS_CLES_PAR_CODE and not _cite_le_critere(ev.citation, code):
                    res.alertes.append(
                        Alerte(
                            type="citation_hors_critere",
                            message=f"La citation ne prouve pas le critère « {c.libelle} » "
                            "(aucun mot-clé attendu) : statut rétrogradé à inconnu.",
                            extrait=ev.citation[:200],
                        )
                    )
                else:
                    statut, citation = ev.statut, ev.citation
            else:
                res.alertes.append(
                    Alerte(
                        type="citation_rejetee",
                        message=f"Citation non vérifiable pour le critère « {c.libelle} » : statut rétrogradé à inconnu.",
                        extrait=(ev.citation or "")[:200] or None,
                    )
                )
        source = "llm"
        if _code(c) == CodeCritere.FORMATION.value:
            apres = moteur_regles.applique_equivalence_formation(statut, mois_log)
            if apres != statut:
                statut, source = apres, "calcule"
                citation = _citation_logistique(profil)
                explication = (
                    f"Équivalence : {mois_log} mois d'expérience en poste logistique "
                    f"(seuil {moteur_regles.SEUIL_EXPERIENCE_EQUIVALENTE_MOIS} mois, règle 6.2)."
                )
        resultats[c.id] = StatutCritereResultat(
            critere_id=c.id, statut=statut, source=source,  # type: ignore[arg-type]
            citation=citation, explication=explication,
        )

    for c in criteres:
        r = resultats[c.id]
        res.statuts.append(r)
        res.entrees_moteur[str(c.id)] = StatutCritereAvecNiveau(
            niveau=c.niveau,
            statut=r.statut,
            libelle=c.libelle,
            citation=r.citation,
            explication=(
                _motif_management(profil, r.statut)
                if _code(c) == CodeCritere.MANAGEMENT.value
                else ""
            ),
            est_francais=_code(c) == CodeCritere.FRANCAIS.value,
        )
    return res
