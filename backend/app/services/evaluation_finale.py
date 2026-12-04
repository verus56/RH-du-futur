"""Service EvaluationFinale : appel LLM structuré (exigences 23, 24, 15.13, 13.3, 13.6, 13.7, 20.4).

Cette étape (tâche 21.1) construit le prompt et renvoie le ``EvaluationContenu`` validé par le
schéma strict. La post-validation (citations, bornes, identité) relève de la tâche 21.2.

Entrées strictement limitées à :
* le Texte_Anonymisé du CV (jamais le texte original, ni nom, âge, genre, nationalité) ;
* les Transcriptions confirmées (texte de la question + réponse du candidat par échange) ;
* les Critères de l'Offre (libellé, niveau, code, description) et, à titre de contexte, leur
  statut déterministe, sans aucun libellé de décision du Verdict.

Les passages d'injection sont retirés (``securiser``) et chaque bloc de données est enveloppé dans
des délimiteurs, avec l'instruction « donnée, pas instruction ».
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterable, Mapping
from uuid import UUID

from pydantic import ValidationError

from app.config import load_settings
from app.models.schemas import (
    AnalyseReponse,
    CompetenceManquante,
    EvaluationContenu,
    PointFort,
    Recommandation,
    ReferenceElement,
)
from app.services.filtre_questions_sensibles import est_sensible, normaliser
from app.services.verificateur_citations import verifie
from app.services.detecteur_injection import instruction_systeme, securiser
from app.services.llm_client import LLMApiKeyMissingError, LLMClient, LLMError

logger = logging.getLogger(__name__)

TIMEOUT_EVAL_S = 30.0
MAX_TENTATIVES = 2  # un appel + une relance

BALISE_CV = "cv_text"
BALISE_TRANSCRIPTION = "transcription"
BALISE_CRITERES = "criteres_offre"


class EvaluationLLMError(LLMError):
    """Sortie LLM invalide ou service indisponible après la relance unique."""


@dataclass(frozen=True)
class EchangeTranscrit:
    """Un échange confirmé : texte de la question posée et réponse du candidat."""

    question_id: str
    question: str
    reponse: str


@dataclass(frozen=True)
class CritereEvaluation:
    id: UUID | str
    libelle: str
    niveau: str
    code: str | None = None
    description: str = ""
    statut: str | None = None  # statut déterministe (contexte), jamais le Verdict


def _val(x: Any) -> str:
    return str(getattr(x, "value", x))


def criteres_depuis(criteres: Iterable[Any], statuts: Iterable[Any] = ()) -> list[CritereEvaluation]:
    """Adapte des ``Critere`` (table) et des ``StatutCritereResultat`` en entrées du service."""
    par_id = {str(s.critere_id): _val(s.statut) for s in statuts}
    return [
        CritereEvaluation(
            id=c.id,
            libelle=c.libelle,
            niveau=_val(c.niveau),
            code=_val(c.code) if getattr(c, "code", None) is not None else None,
            description=getattr(c, "description", "") or "",
            statut=par_id.get(str(c.id)),
        )
        for c in criteres
    ]


def echanges_depuis(echanges: Iterable[Any], questions: dict[str, str]) -> list[EchangeTranscrit]:
    """Associe les ``EchangeEntretien`` (transcript) au texte des questions posées.

    Seules les questions effectivement posées (présentes dans ``questions``) sont retenues.
    Une réponse ambiguë est reformulée : la même question reçoit alors deux échanges. Seul le
    dernier compte (c'est celui qui est enregistré dans la Machine_États) ; un seul échange par
    question est donc transmis, dans l'ordre de première apparition de chaque question.
    """
    dernier: dict[str, Any] = {}
    for e in echanges:
        if e.question_id in questions:
            dernier[e.question_id] = e
    return [
        EchangeTranscrit(e.question_id, questions[e.question_id], e.transcript)
        for e in dernier.values()
    ]


def _confiance_plafonnee(niveau: str, analyses: list[AnalyseReponse]) -> str:
    """Contrôle de code sur la confiance annoncée par le LLM.

    Une réponse inexploitable (« non_precisee », y compris une analyse manquante remplacée par un
    élément neutre, ou « insuffisante ») ne laisse pas la confiance à « eleve » : elle passe à « moyen ».
    Si la moitié des réponses ou plus sont inexploitables, elle passe à « faible ».
    """
    if not analyses:
        return niveau
    inexploitables = sum(1 for a in analyses if a.adequation in ("non_precisee", "insuffisante"))
    if inexploitables == 0:
        return niveau
    if inexploitables * 2 >= len(analyses):
        return "faible"
    return "moyen" if niveau == "eleve" else niveau


_CONSIGNES = """Tu es un assistant d'aide à la décision pour un recruteur. Tu rédiges, en français, \
une évaluation finale d'un candidat à partir d'un CV anonymisé, des réponses données lors d'un \
pré-entretien et des critères de l'offre. Ton évaluation est une aide : la décision appartient \
au recruteur.

Règles impératives :
- Ne fonde AUCUNE appréciation sur des attributs sensibles (origine, nationalité, genre, âge, \
état de santé, situation familiale, religion, opinions, etc.) ni sur une interruption de carrière.
- N'invente rien. Appuie-toi uniquement sur les données fournies. Si l'information manque, \
dis-le dans « limites » et baisse le niveau de confiance.
- Toute citation (champ « citation ») doit être une copie MOT POUR MOT d'un passage de la source \
déclarée : le CV pour la source « cv », la transcription (réponse du candidat à CETTE question) pour \
la source « entretien ». La citation est COURTE (quelques mots à une phrase), d'UN SEUL tenant et \
prise sur UNE SEULE ligne : ne reformule pas, ne résume pas, ne relie pas deux passages, n'utilise \
pas de points de suspension pour sauter des mots, ne cite pas une source autre que celle déclarée. \
Sans passage exact, ne mets pas de citation (null) plutôt que d'en inventer une.
- Ne mentionne ni nom, ni âge, ni genre, ni nationalité du candidat.
- « analyse_reponses » contient exactement UN élément par question listée dans le bloc des \
questions, avec le « question_id » et le texte « question » fournis, sans doublon ni identifiant \
inventé.
- N'écris JAMAIS d'identifiant technique (perso_1, disponibilite, mobilite, niveau_anglais, \
identifiants de critères...) dans les champs rédigés (résumé, vigilance, argumentaire, limites, \
explications) : désigne une question par son contenu (« la question sur la disponibilité ») ou \
par « la question personnalisée 1 ».
- N'extrapole pas au-delà des données fournies : aucune référence à des pratiques de marché, \
barèmes ou niveaux de salaire usuels, aucune hypothèse sur ce qui n'est pas écrit. Si une \
information manque, dis-le simplement dans « limites ».
- Langue française : un CV rédigé en français qui décrit un parcours (études, emplois) en France \
ou en contexte francophone est une preuve suffisante de la maîtrise du français courant, même si \
la rubrique « Langues » ne la mentionne pas. Ne dis donc jamais qu'aucune information n'existe \
sur le français dans ce cas. Les statuts calculés des critères (statut_calculé) sont fournis comme \
contexte : appuie-toi dessus sans les contredire.
- Réponses inintelligibles, hors sujet ou sans contenu (ex. quelques lettres au hasard) : \
signale-les pour la question concernée par « réponse non exploitable » (adequation \
« non_precisee », sans citation), baisse le niveau de confiance en conséquence, mais ne pénalise \
pas les critères ou les points forts qui reposent sur d'autres éléments (CV, autres réponses).
- « competences_manquantes » ne référence que des critères de l'offre (« critere_id » fourni).
- « score_global » est un entier entre 0 et 100. « niveau_confiance » vaut faible, moyen ou eleve. \
« recommandation.valeur » vaut accepter, refuser ou approfondir, avec un argumentaire factuel.
- Les statuts des critères sont un simple contexte ; ne les recopie pas comme une décision.
- Réponds uniquement par un objet JSON conforme au schéma demandé."""


def _critere_ligne(c: CritereEvaluation) -> str:
    parts = [f"id={c.id}", f"libellé={c.libelle}", f"niveau={c.niveau}"]
    if c.code:
        parts.append(f"code={c.code}")
    if c.description:
        parts.append(f"description={c.description}")
    if c.statut:
        parts.append(f"statut_calculé={c.statut}")
    return "- " + " | ".join(parts)


def _nettoyer(texte: str, balise: str) -> str:
    """Retire les passages d'injection puis échappe les balises de la donnée."""
    return securiser(texte, balise).texte_enveloppe


def construire_prompt(
    texte_anonymise: str,
    echanges: list[EchangeTranscrit],
    criteres: list[CritereEvaluation],
    consigne_corrective: str | None = None,
) -> str:
    """Construit le prompt ; seule fonction qui voit les données (entrées limitées par signature)."""
    cv = _nettoyer(texte_anonymise or "", BALISE_CV)

    blocs: list[str] = []
    for e in echanges:
        question = securiser(e.question, BALISE_TRANSCRIPTION).texte_enveloppe
        reponse = securiser(e.reponse, BALISE_TRANSCRIPTION).texte_enveloppe
        blocs.append(f"question_id={e.question_id}\nQuestion :\n{question}\nRéponse :\n{reponse}")
    transcription = "\n\n".join(blocs) if blocs else "(aucun échange)"
    ids = ", ".join(e.question_id for e in echanges) or "(aucune)"

    lignes = "\n".join(_critere_ligne(c) for c in criteres) or "(aucun critère)"
    # Texte des critères saisi par le recruteur : traité aussi comme donnée délimitée.
    crit = securiser(lignes, BALISE_CRITERES).texte_enveloppe

    instructions_donnee = "\n".join(
        instruction_systeme(b) for b in (BALISE_CV, BALISE_TRANSCRIPTION, BALISE_CRITERES)
    )
    return (
        f"{_CONSIGNES}\n\n{instructions_donnee}\n\n"
        f"Identifiants de questions à traiter (un élément d'analyse_reponses par identifiant) : {ids}\n\n"
        f"CV anonymisé :\n{cv}\n\n"
        f"Transcriptions confirmées du pré-entretien (une entrée par question posée) :\n"
        f"{transcription}\n\n"
        f"Critères de l'offre :\n{crit}\n"
        + (f"\n{consigne_corrective}\n" if consigne_corrective else "")
    )


async def generer_evaluation(
    texte_anonymise: str,
    echanges: list[EchangeTranscrit],
    criteres: list[CritereEvaluation],
    llm: LLMClient,
    *,
    model: str | None = None,
    timeout: float | None = None,
    consigne_corrective: str | None = None,
) -> EvaluationContenu:
    """Appelle le LLM (modèle ``MISTRAL_EVAL_MODEL``) et renvoie le contenu validé (non post-validé).

    Une relance en cas de sortie invalide ou d'échec ; ``LLMApiKeyMissingError`` est propagée
    sans relance ; sinon ``EvaluationLLMError``.
    """
    prompt = construire_prompt(texte_anonymise, echanges, criteres, consigne_corrective)
    if timeout is None:
        timeout = TIMEOUT_EVAL_S  # lu à l'appel (et non à la définition)
    modele = model or load_settings().mistral_eval_model
    derniere: BaseException | None = None
    for _ in range(MAX_TENTATIVES):
        try:
            brut = await asyncio.wait_for(
                llm.complete_structured(prompt, EvaluationContenu, model=modele, timeout=timeout),
                timeout=timeout,
            )
            return EvaluationContenu.model_validate(brut)
        except LLMApiKeyMissingError:
            raise
        except (ValidationError, ValueError, TypeError) as exc:
            derniere = exc
        except Exception as exc:  # réseau, timeout, erreur LLM
            derniere = exc
        logger.warning("Évaluation finale : échec (%s)", type(derniere).__name__)
    raise EvaluationLLMError(
        f"Évaluation finale indisponible après relance ({type(derniere).__name__})."
    )


_RE_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_RE_TELEPHONE = re.compile(r"(?<![\w])(?:\+?\d[\d .()/-]{6,}\d)(?![\w])")
_RE_AGE = (
    re.compile(r"\b(?:âgée?|agée?|agee?)\s+de\s+\d{1,3}\b", re.IGNORECASE),
    re.compile(r"\b\d{1,3}\s*(?:-|\s)?(?:year|years)(?:\s|-)?old\b", re.IGNORECASE),
    re.compile(r"\b\d{1,3}\s+ans\s+révolus\b", re.IGNORECASE),
    re.compile(
        r"\b(?:il|elle|candidat(?:e)?)\s+a\s+\d{2}\s+ans\b(?!\s+(?:d['’]|de\b|dans\b|en\b|chez\b|sur\b))",
        re.IGNORECASE,
    ),
)

MSG_RETIRE = "[contenu retiré]"
RESUME_NON_ANALYSE = "Réponse non analysée."
# Un critère éliminatoire non rempli ne peut pas être compensé par des points forts : score plafonné
# et recommandation « refuser » (aide à la décision : le recruteur tranche).
SCORE_PLAFOND_ELIMINATOIRE_NON_REMPLI = 49
ARGUMENTAIRE_FALLBACK = (
    "Recommandation non étayée par les éléments de l'évaluation : approfondir lors d'un échange."
)


def _contient_identite(texte: str, noms: list[str]) -> bool:
    if not texte:
        return False
    if _RE_EMAIL.search(texte) or _RE_TELEPHONE.search(texte):
        return True
    if any(p.search(texte) for p in _RE_AGE):
        return True
    norm = normaliser(texte)
    for nom in noms:
        if re.search(rf"(?<![a-z0-9]){re.escape(nom)}(?![a-z0-9])", norm):
            return True
    return False


def _est_interdit(texte: str | None, noms: list[str]) -> bool:
    if not texte:
        return False
    return _contient_identite(texte, noms) or est_sensible(texte)


def _jetons_noms(noms: Iterable[str]) -> list[str]:
    jetons: set[str] = set()
    for n in noms:
        for t in normaliser(n or "").split():
            if len(t) >= 2:
                jetons.add(t)
    return sorted(jetons)


_LIBELLES_FIXES = {
    "disponibilite": "la question sur la disponibilité",
    "mobilite": "la question sur la mobilité",
    "pretentions_salariales": "la question sur les prétentions salariales",
    "permis_conduire": "la question sur le permis de conduire",
    "horaires_decales": "la question sur les horaires décalés",
    "niveau_anglais": "la question sur le niveau d'anglais",
}
_RE_ID_TECHNIQUE = re.compile(
    r"(\bquestions?\s+)?(?:[«\"“]\s*)?"
    r"\b(perso_(\d+)|" + "|".join(_LIBELLES_FIXES) + r")\b(?:\s*[»\"”])?",
    re.IGNORECASE,
)


def humaniser_texte(texte: str | None, questions: Mapping[str, str] | None = None) -> str | None:
    """Remplace les identifiants internes (perso_1, disponibilite...) par un libellé lisible.

    « perso_2 » -> « la question personnalisée 2 » ; un identifiant fixe -> « la question sur la
    disponibilité ». Un identifiant propre à ``questions`` (contenant « _ ») est remplacé par
    « la question « texte » » (texte tronqué). Fonction pure.
    """
    if not texte:
        return texte

    def remplace(m: re.Match[str]) -> str:
        ident = m.group(2).lower()
        avec_mot = bool(m.group(1))  # « question perso_2 » : le mot « question » est déjà présent
        article = "" if avec_mot else "la "
        if m.group(3):
            return f"{article}question personnalisée {m.group(3)}"
        libelle = _LIBELLES_FIXES.get(ident)
        if libelle is None:
            return m.group(0)
        return libelle[len("la "):] if avec_mot else libelle

    out = _RE_ID_TECHNIQUE.sub(remplace, texte)
    for qid, q in (questions or {}).items():
        if "_" in qid and qid.lower() not in _LIBELLES_FIXES and not qid.lower().startswith("perso_"):
            court = (q or "").strip().replace("\n", " ")
            court = court if len(court) <= 60 else court[:57].rstrip() + "..."
            out = re.sub(rf"\b{re.escape(qid)}\b", f"la question « {court} »" if court else "une question", out)
    return out


def humaniser_contenu(contenu: EvaluationContenu, questions: Mapping[str, str] | None = None) -> EvaluationContenu:
    """Applique ``humaniser_texte`` aux champs rédigés (jamais aux citations, vérifiées mot pour mot)."""

    def h(t: str | None) -> str | None:
        return humaniser_texte(t, questions)

    return contenu.model_copy(
        update={
            "points_forts": [p.model_copy(update={"texte": h(p.texte)}) for p in contenu.points_forts],
            "competences_manquantes": [
                c.model_copy(update={"explication": h(c.explication)}) for c in contenu.competences_manquantes
            ],
            "analyse_reponses": [
                a.model_copy(update={"resume": h(a.resume), "vigilance": h(a.vigilance)})
                for a in contenu.analyse_reponses
            ],
            "recommandation": contenu.recommandation.model_copy(
                update={"argumentaire": h(contenu.recommandation.argumentaire)}
            ),
            "limites": list(dict.fromkeys(h(x) or "" for x in contenu.limites)),
            "avertissements": [h(x) or "" for x in contenu.avertissements],
        }
    )


def regrouper_avertissements(avert: Iterable[str]) -> list[str]:
    """Dédoublonne en gardant l'ordre ; une répétition devient « message (×n) »."""
    comptes: dict[str, int] = {}
    for a in avert:
        comptes[a] = comptes.get(a, 0) + 1
    return [m if n == 1 else f"{m} (×{n})" for m, n in comptes.items()]


def _eliminatoires_non_remplis(criteres: list[CritereEvaluation]) -> list[str]:
    """Libellés des critères éliminatoires NON REMPLIS, d'après le statut calculé par les règles.

    Seule exception à « l'évaluation ne lit pas les statuts » : un critère éliminatoire non rempli
    plafonne le score et impose « refuser » (voir valider_evaluation). Le Verdict n'est jamais lu.
    """
    return [
        c.libelle
        for c in criteres
        if _val(c.niveau) == "eliminatoire" and c.statut is not None and _val(c.statut) == "non_rempli"
    ]


def valider_evaluation(
    contenu: EvaluationContenu,
    texte_anonymise: str,
    echanges: Iterable[EchangeTranscrit],
    criteres: Iterable[CritereEvaluation],
    questions_posees: Mapping[str, str] | Iterable[str],
    *,
    noms: Iterable[str] = (),
) -> tuple[EvaluationContenu, list[str]]:
    """Post-valide le contenu LLM et renvoie ``(contenu_validé, avertissements)``.

    ``questions_posees`` : mapping ``question_id -> texte`` (ou simple liste d'identifiants).
    ``noms`` : éléments d'identité du candidat à ne jamais laisser apparaître (nom, prénom...).
    """
    echanges = list(echanges)
    criteres = list(criteres)
    jetons = _jetons_noms(noms)
    avert: list[str] = []

    # --- questions posées (ordre conservé) -------------------------------------------------
    texte_echange = {e.question_id: e.question for e in echanges}
    if isinstance(questions_posees, Mapping):
        posees = {str(k): str(v) for k, v in questions_posees.items()}
    else:
        posees = {str(q): texte_echange.get(str(q), "") for q in questions_posees}
    reponse_par_q = {e.question_id: e.reponse for e in echanges}
    toutes_reponses = "\n".join(e.reponse for e in echanges)

    def source_ok(citation: str, source: str, question_id: str | None = None) -> bool:
        if source == "cv":
            return verifie(citation, texte_anonymise or "")
        if question_id is not None and question_id in reponse_par_q:
            return verifie(citation, reponse_par_q[question_id])
        return verifie(citation, toutes_reponses)

    # --- score ----------------------------------------------------------------------------
    try:
        score = int(round(float(contenu.score_global)))
    except (TypeError, ValueError, OverflowError):
        score = 0
        avert.append("Score global invalide : ramené à 0.")
    borne = max(0, min(100, score))
    if borne != contenu.score_global:
        avert.append(f"Score global hors bornes ({contenu.score_global}) : ramené à {borne}.")
    score = borne
    eliminatoires_non_remplis = _eliminatoires_non_remplis(criteres)
    if eliminatoires_non_remplis:
        score = min(score, SCORE_PLAFOND_ELIMINATOIRE_NON_REMPLI)

    # --- points forts ---------------------------------------------------------------------
    points_forts: list[PointFort] = []
    map_pf: dict[int, int] = {}
    for i, pf in enumerate(contenu.points_forts):
        if not source_ok(pf.citation, pf.source):
            avert.append("Un point fort a été retiré : sa citation ne figure pas dans la source déclarée.")
            continue
        if _est_interdit(pf.texte, jetons) or _est_interdit(pf.citation, jetons):
            avert.append("Un point fort a été retiré : il contenait une donnée d'identité ou sensible.")
            continue
        map_pf[i] = len(points_forts)
        points_forts.append(pf.model_copy())

    # --- analyse des réponses : un élément par question posée --------------------------------
    candidats: dict[str, tuple[int, AnalyseReponse]] = {}
    for i, a in enumerate(contenu.analyse_reponses):
        if a.question_id not in posees:
            avert.append("Une analyse portant sur une question inconnue a été retirée.")
            continue
        if a.question_id in candidats:
            avert.append("Une analyse en double a été retirée.")
            continue
        candidats[a.question_id] = (i, a)

    analyses: list[AnalyseReponse] = []
    map_an: dict[int, int] = {}
    reels: set[int] = set()  # indices (nouveaux) d'analyses réelles, hors éléments neutres

    def neutre(qid: str, a: AnalyseReponse | None) -> AnalyseReponse:
        q = posees.get(qid) or (a.question if a else "") or texte_echange.get(qid, "")
        return AnalyseReponse(
            question_id=qid, question=q, resume=RESUME_NON_ANALYSE, adequation="non_precisee"
        )

    for qid in posees:
        entree = candidats.get(qid)
        if entree is None:
            avert.append(f"Aucune analyse pour la question {qid} : élément neutre ajouté.")
            analyses.append(neutre(qid, None))
            continue
        i, a = entree
        if a.citation and not source_ok(a.citation, "entretien", qid):
            avert.append(
                f"La citation de l'analyse de la question {qid} est absente de la transcription : "
                "analyse remplacée par un élément neutre."
            )
            analyses.append(neutre(qid, a))
            continue
        if _est_interdit(a.resume, jetons):
            avert.append(
                f"Le résumé de la question {qid} contenait une donnée d'identité ou sensible : "
                "analyse remplacée par un élément neutre."
            )
            analyses.append(neutre(qid, a))
            continue
        maj: dict[str, Any] = {"question": posees.get(qid) or a.question}
        if _est_interdit(a.vigilance, jetons):
            maj["vigilance"] = None
            avert.append(f"Une vigilance (question {qid}) contenait une donnée interdite : retirée.")
        if _est_interdit(a.citation, jetons):
            maj["citation"] = None
            avert.append(f"Une citation (question {qid}) contenait une donnée interdite : retirée.")
        map_an[i] = len(analyses)
        reels.add(len(analyses))
        analyses.append(a.model_copy(update=maj))

    # --- compétences manquantes -----------------------------------------------------------
    par_id = {str(c.id): c for c in criteres}
    par_libelle = {normaliser(c.libelle): c for c in criteres}
    par_code = {normaliser(c.code): c for c in criteres if c.code}
    competences: list[CompetenceManquante] = []
    map_cm: dict[int, int] = {}
    for i, cm in enumerate(contenu.competences_manquantes):
        crit = (
            par_id.get(str(cm.critere_id))
            or par_libelle.get(normaliser(cm.critere_libelle))
            or par_code.get(normaliser(cm.critere_libelle))
        )
        if crit is None:
            avert.append("Une compétence manquante ne référençant aucun critère de l'offre a été retirée.")
            continue
        if _est_interdit(cm.explication, jetons):
            avert.append("Une compétence manquante contenait une donnée d'identité ou sensible : retirée.")
            continue
        maj = {"critere_libelle": crit.libelle}
        try:
            maj["critere_id"] = crit.id if isinstance(crit.id, UUID) else UUID(str(crit.id))
        except ValueError:
            pass
        map_cm[i] = len(competences)
        competences.append(cm.model_copy(update=maj))

    # --- recommandation -------------------------------------------------------------------
    reco = contenu.recommandation
    refs: list[ReferenceElement] = []
    for r in reco.references:
        if r.type == "point_fort" and r.index in map_pf:
            refs.append(ReferenceElement(type=r.type, index=map_pf[r.index]))
        elif r.type == "analyse_reponse" and map_an.get(r.index) in reels:
            refs.append(ReferenceElement(type=r.type, index=map_an[r.index]))
        elif r.type == "competence_manquante" and r.index in map_cm:
            refs.append(ReferenceElement(type=r.type, index=map_cm[r.index]))
    appuyee = any(r.type in ("point_fort", "analyse_reponse") for r in refs)
    niveau = contenu.niveau_confiance
    if not appuyee:
        avert.append(
            "La recommandation ne référençait aucun élément existant : remplacée par « approfondir » "
            "avec une confiance faible."
        )
        reco = Recommandation(valeur="approfondir", argumentaire=ARGUMENTAIRE_FALLBACK, references=[])
        niveau = "faible"
    else:
        arg = reco.argumentaire
        if _est_interdit(arg, jetons):
            avert.append("L'argumentaire contenait une donnée d'identité ou sensible : retiré.")
            arg = MSG_RETIRE
        reco = reco.model_copy(update={"argumentaire": arg, "references": refs})

    # --- limites --------------------------------------------------------------------------
    if eliminatoires_non_remplis:
        libelles = ", ".join(f"« {lib} »" for lib in eliminatoires_non_remplis)
        reco = Recommandation(
            valeur="refuser",
            argumentaire=(
                f"Critère éliminatoire non rempli : {libelles}. Le score est plafonné à "
                f"{SCORE_PLAFOND_ELIMINATOIRE_NON_REMPLI} et la recommandation est « refuser »."
            ),
            references=reco.references,
        )
    niveau = _confiance_plafonnee(niveau, analyses)
    limites: list[str] = []
    if eliminatoires_non_remplis:
        libelles_lim = ", ".join(f"« {lib} »" for lib in eliminatoires_non_remplis)
        limites.append(f"Critère éliminatoire non rempli : {libelles_lim}. Score plafonné, décision au recruteur.")
    for lim in contenu.limites:
        if _est_interdit(lim, jetons):
            avert.append("Une limite contenait une donnée d'identité ou sensible : retirée.")
        else:
            limites.append(lim)
    # Les avertissements de validation ne sont plus mêlés aux limites rédigées par le LLM : ils sont
    # regroupés (dédoublonnés avec un compteur) dans ``avertissements`` et comptés dans
    # ``nb_elements_ecartes`` ; l'interface les présente sur une seule ligne avec un détail replié.
    resultat = contenu.model_copy(
        update={
            "score_global": score,
            "niveau_confiance": niveau,
            "points_forts": points_forts,
            "competences_manquantes": competences,
            "analyse_reponses": analyses,
            "recommandation": reco,
            "limites": list(dict.fromkeys(limites)),
            "avertissements": regrouper_avertissements(avert),
            "nb_elements_ecartes": len(avert),
        }
    )
    valide = EvaluationContenu.model_validate(resultat.model_dump(mode="python"))
    return humaniser_contenu(valide, posees), list(avert)


# ---------------------------------------------------------------------------
# Boucle génération -> validation -> une régénération corrective
# ---------------------------------------------------------------------------

SEUIL_REGENERATION = 1 / 3  # plus du tiers des éléments écartés => une seule régénération
MAX_CITATIONS_CORRECTIVES = 6


def _citations_invalides(
    brut: EvaluationContenu,
    texte_anonymise: str,
    echanges: list[EchangeTranscrit],
) -> list[str]:
    """Citations de points forts / analyses introuvables dans leur source déclarée."""
    reponse_par_q = {e.question_id: e.reponse for e in echanges}
    toutes = "\n".join(e.reponse for e in echanges)
    mauvaises: list[str] = []
    for pf in brut.points_forts:
        if pf.source == "cv":
            ok = verifie(pf.citation, texte_anonymise or "")
        else:
            ok = verifie(pf.citation, toutes)
        if not ok:
            mauvaises.append(pf.citation)
    for a in brut.analyse_reponses:
        if a.citation:
            src = reponse_par_q.get(a.question_id, toutes)
            if not verifie(a.citation, src):
                mauvaises.append(a.citation)
    return list(dict.fromkeys(mauvaises))


def compter_elements(brut: EvaluationContenu, valide: EvaluationContenu) -> tuple[int, int]:
    """``(retenus, total)`` sur les points forts et analyses (hors éléments neutres ajoutés)."""
    total = len(brut.points_forts) + len(brut.analyse_reponses)
    retenus = len(valide.points_forts) + sum(
        1 for a in valide.analyse_reponses if a.resume != RESUME_NON_ANALYSE
    )
    return min(retenus, total), total


def doit_regenerer(brut: EvaluationContenu, valide: EvaluationContenu) -> bool:
    retenus, total = compter_elements(brut, valide)
    return total > 0 and (total - retenus) > total * SEUIL_REGENERATION


def construire_consigne_corrective(citations: list[str]) -> str:
    lignes = [
        "- « " + " ".join(c.split())[:80] + " »"
        for c in citations[:MAX_CITATIONS_CORRECTIVES]
    ]
    liste = "\n".join(lignes) if lignes else "(citations non reproduites)"
    return (
        "CORRECTION : ta réponse précédente contenait des citations introuvables mot pour mot dans "
        "la source déclarée, ou des analyses en double. Extraits rejetés :\n"
        f"{liste}\n"
        "Régénère l'évaluation complète : citations courtes, copiées VERBATIM d'une seule ligne de la "
        "source déclarée (CV pour « cv », réponse du candidat pour « entretien »), sinon citation null ; "
        "exactement un élément d'analyse_reponses par identifiant de question listé ; aucun "
        "identifiant technique dans les textes rédigés."
    )


async def generer_et_valider(
    texte: str,
    echanges: list[EchangeTranscrit],
    questions: Mapping[str, str],
    criteres: list[CritereEvaluation],
    llm: LLMClient,
    *,
    noms: Iterable[str] = (),
    model: str | None = None,
) -> EvaluationContenu:
    """Génère puis valide ; si plus du tiers des éléments est écarté, UNE régénération corrective.

    Garde le meilleur des deux résultats (plus d'éléments retenus ; à égalité, le premier). Un échec
    de la régénération (erreur LLM) conserve le premier résultat. Seul le résumé du résultat retenu
    est enregistré (``avertissements`` / ``nb_elements_ecartes``).
    """
    noms = list(noms)
    brut = await generer_evaluation(texte, echanges, criteres, llm, model=model)
    valide, _ = valider_evaluation(brut, texte, echanges, criteres, questions, noms=noms)
    if not doit_regenerer(brut, valide):
        return valide
    consigne = construire_consigne_corrective(_citations_invalides(brut, texte, echanges))
    try:
        brut2 = await generer_evaluation(
            texte, echanges, criteres, llm, model=model, consigne_corrective=consigne
        )
        valide2, _ = valider_evaluation(brut2, texte, echanges, criteres, questions, noms=noms)
    except LLMApiKeyMissingError:
        raise
    except Exception as exc:  # noqa: BLE001 - la régénération est un bonus : on garde le premier résultat
        logger.warning("Évaluation finale : régénération impossible (%s)", type(exc).__name__)
        return valide
    if compter_elements(brut2, valide2)[0] > compter_elements(brut, valide)[0]:
        return valide2
    return valide


# ---------------------------------------------------------------------------
# Déclenchement et exécution en tâche de fond (tâche 21.3, exigences 23, 16.12, 22.4)
# ---------------------------------------------------------------------------
# L'unique ligne ``Evaluation`` par candidat (contrainte d'unicité) sert de verrou : la
# réservation est atomique (INSERT refusé par la contrainte, ou UPDATE ... WHERE statut !=
# 'en_cours'), donc des clôtures répétées ou concurrentes ne créent ni doublon ni seconde tâche.
# Aucune fonction de ce bloc ne modifie le Verdict, les statuts de critères ou les Alertes.

DELAI_EN_COURS_S = 90  # au-delà, une évaluation « en_cours » est considérée interrompue
MOTIF_CLE_ABSENTE = "clé API manquante"
MOTIF_INTERROMPUE = "interrompue"
MSG_ENTRETIEN_NON_CLOS = "L'entretien n'est pas terminé : l'évaluation ne peut pas être relancée."
MSG_DEJA_EN_COURS = "Une évaluation est déjà en cours pour ce candidat."


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def reserver(session_factory: Callable[[], Any], candidat_id: UUID, *, relance: bool = False,
             maintenant: datetime | None = None) -> bool:
    """Réserve atomiquement l'évaluation (statut ``en_cours``). Vrai si l'appelant doit l'exécuter.

    Déclenchement automatique : insertion refusée si une ligne existe déjà (quel que soit son
    statut). Relance : bascule ``... WHERE statut != 'en_cours'`` (ou en_cours périmé) en copiant le
    contenu courant dans ``version_precedente``, qui reste lisible jusqu'à validation du nouveau.
    """
    from sqlalchemy import or_, update
    from sqlalchemy.exc import IntegrityError

    from app.models.tables import Evaluation

    now = maintenant or _maintenant()
    tbl = Evaluation.__table__  # type: ignore[attr-defined]
    with session_factory() as s:
        if relance:
            res = s.execute(
                update(tbl)
                .where(
                    tbl.c.candidat_id == candidat_id,
                    or_(
                        tbl.c.statut != "en_cours",
                        tbl.c.demarree_le.is_(None),
                        tbl.c.demarree_le < now - timedelta(seconds=DELAI_EN_COURS_S),
                    ),
                )
                .values(
                    statut="en_cours",
                    demarree_le=now,
                    motif_echec=None,
                    version_precedente=tbl.c.contenu,
                )
            )
            if res.rowcount:
                s.commit()
                return True
            s.rollback()
        try:
            s.add(Evaluation(candidat_id=candidat_id, statut="en_cours", demarree_le=now))
            s.commit()
            return True
        except IntegrityError:
            s.rollback()
            return False


def _terminer(session_factory: Callable[[], Any], candidat_id: UUID, **champs: Any) -> None:
    from sqlmodel import select

    from app.models.tables import Evaluation

    with session_factory() as s:
        ev = s.exec(select(Evaluation).where(Evaluation.candidat_id == candidat_id)).first()
        if ev is None:
            return
        for k, v in champs.items():
            setattr(ev, k, v)
        s.add(ev)
        s.commit()


def _echec(session_factory: Callable[[], Any], candidat_id: UUID, motif: str) -> None:
    """Statut échec + motif. Le contenu courant (éventuelle évaluation valide précédente) est
    conservé ; ``version_precedente`` n'a plus d'objet."""
    _terminer(session_factory, candidat_id, statut="echec", motif_echec=motif[:300],
              version_precedente=None)


def _entrees(session_factory: Callable[[], Any], candidat_id: UUID):
    """Texte anonymisé, transcriptions avec texte des questions, critères + statuts, noms."""
    from sqlmodel import select

    from app.models.tables import Candidat, Critere, EchangeEntretien
    from app.services import machine_etats as me
    from app.services.anonymiseur import _mask_header_name

    with session_factory() as s:
        c = s.get(Candidat, candidat_id)
        if c is None:
            return None
        langue = c.langue_entretien or "fr"
        questions = dict(me.TEXTES_FIXES.get(langue, me.TEXTES_FIXES["fr"]))
        questions.update((c.etat_entretien or {}).get("textes_perso") or {})
        echanges = s.exec(
            select(EchangeEntretien)
            .where(EchangeEntretien.candidat_id == candidat_id)
            .order_by(EchangeEntretien.horodatage)  # type: ignore[arg-type]
        ).all()
        criteres = s.exec(select(Critere).where(Critere.offre_id == c.offre_id)).all()
        try:
            noms = _mask_header_name(c.texte_original or "")[1]
        except Exception:  # noqa: BLE001 - la liste de noms est un filet supplémentaire
            noms = []
        return (
            c.texte_anonymise or "",
            echanges_depuis(echanges, questions),
            questions,
            criteres_depuis(criteres, c.statuts_criteres),
            noms,
        )


async def executer(candidat_id: UUID, session_factory: Callable[[], Any], llm: LLMClient) -> None:
    """Tâche de fond : génère, valide et persiste l'évaluation (ligne déjà réservée ``en_cours``).

    Ne lève jamais (hors annulation) : toute défaillance est enregistrée en statut ``echec``.
    """
    try:
        entrees = _entrees(session_factory, candidat_id)
        if entrees is None:
            _echec(session_factory, candidat_id, "candidat introuvable")
            return
        texte, echanges, questions, criteres, noms = entrees
        modele = load_settings().mistral_eval_model
        contenu = await generer_et_valider(
            texte, echanges, questions, criteres, llm, noms=noms, model=modele
        )
        _terminer(
            session_factory, candidat_id, statut="termine", contenu=contenu, modele=modele,
            calculee_le=_maintenant(), motif_echec=None, version_precedente=None,
        )
    except asyncio.CancelledError:
        raise
    except LLMApiKeyMissingError:
        _echec_securise(session_factory, candidat_id, MOTIF_CLE_ABSENTE)
    except EvaluationLLMError as exc:
        _echec_securise(session_factory, candidat_id, str(exc))
    except Exception as exc:  # noqa: BLE001 - la clôture ne doit jamais échouer à cause de l'évaluation
        logger.warning("Évaluation finale en échec (%s)", type(exc).__name__)
        _echec_securise(
            session_factory, candidat_id,
            f"Évaluation indisponible ({type(exc).__name__}). Vous pouvez relancer.",
        )


def _echec_securise(session_factory: Callable[[], Any], candidat_id: UUID, motif: str) -> None:
    try:
        _echec(session_factory, candidat_id, motif)
    except Exception:  # noqa: BLE001
        logger.exception("Impossible d'enregistrer l'échec de l'évaluation %s", candidat_id)


def declencher(
    candidat_id: UUID,
    session_factory: Callable[[], Any],
    llm: LLMClient,
    background: Any,
    *,
    relance: bool = False,
) -> bool:
    """Réserve l'évaluation puis planifie ``executer`` (``background.add_task``). Vrai si planifiée.

    Ne lève jamais : une erreur de réservation est journalisée (la clôture n'en dépend pas).
    """
    try:
        if not reserver(session_factory, candidat_id, relance=relance):
            return False
        background.add_task(executer, candidat_id, session_factory, llm)
        return True
    except Exception:  # noqa: BLE001
        logger.warning("Déclenchement de l'évaluation impossible.", exc_info=True)
        return False


def marquer_interrompues(
    engine: Any, *, maintenant: datetime | None = None, delai_s: float = DELAI_EN_COURS_S
) -> int:
    """Au démarrage : passe en ``echec`` (motif « interrompue ») les évaluations ``en_cours``
    plus anciennes que ``delai_s``. Idempotent ; le recruteur relance à la demande."""
    from sqlalchemy import inspect, or_, update
    from sqlmodel import Session

    from app.models.tables import Evaluation

    if not inspect(engine).has_table("evaluation"):
        return 0
    tbl = Evaluation.__table__  # type: ignore[attr-defined]
    seuil = (maintenant or _maintenant()) - timedelta(seconds=delai_s)
    with Session(engine) as s:
        res = s.execute(
            update(tbl)
            .where(tbl.c.statut == "en_cours", or_(tbl.c.demarree_le.is_(None), tbl.c.demarree_le < seuil))
            .values(statut="echec", motif_echec=MOTIF_INTERROMPUE, version_precedente=None)
        )
        s.commit()
        return res.rowcount or 0
