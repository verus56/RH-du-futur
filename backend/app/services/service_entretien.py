"""Service d'entretien : orchestration du pré-entretien (tâche 9.3).

Exigences : 6.4, 6.6, 10.1, 10.3, 10.4, 10.6-10.8, 11.1, 11.2, 11.6, 11.7, 11.9, 11.18, 13.6,
14.1-14.10, 14.18, 14.19, 15.3.

Principes :
- La Machine_États (``machine_etats``) décide seule de la progression et de la clôture ; le LLM
  se limite à (a) formuler 2-3 questions personnalisées, (b) classer/extraire le message du
  candidat (sortie structurée validée par schéma, jamais de verdict).
- Point d'entrée unique ``traiter_message`` pour le texte saisi ET la transcription confirmée :
  ``input_mode`` n'est qu'une métadonnée stockée, sans aucune branche de décision (Property 14).
- Toute sortie du LLM affichée au candidat passe par ``garde_sortie`` ; en cas de refus, d'échec
  ou de dépassement de 20 s, un texte prédéfini est utilisé (14.5, 14.6, 14.8, 14.19).
- Aucun octet audio n'est géré ici : seul du texte est traité et persisté.
"""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from pydantic import BaseModel
from sqlmodel import Session, select

from app.models.enums import CodeCritere, StatutCritere
from app.models.schema_strict import SchemaStrictMixin
from app.models.schemas import Alerte, ReponseStructuree, StatutCritereResultat
from app.models.tables import Candidat, Critere, EchangeEntretien, JournalTour
from app.services import machine_etats as me
from app.services import evaluation_finale, moteur_regles
from app.services.detecteur_injection import MARQUEUR_NEUTRE, neutraliser, securiser
from app.services.filtre_questions_sensibles import est_sensible
from app.services.llm_client import LLMClient
from app.services.moteur_regles import StatutCritereAvecNiveau

logger = logging.getLogger(__name__)

TOKEN_VALIDITE_JOURS = 30  # 10.8
MAX_MESSAGE_CHARS = 2000  # 14.7
TIMEOUT_LLM_S = 20.0  # 14.8
MAX_REPONSE_AGENT_CHARS = 300
DELAI_REPONSE_JOURS = 7
NIVEAUX_CECRL = ("A1", "A2", "B1", "B2", "C1", "C2")
NIVEAU_ANGLAIS_REQUIS_DEFAUT = "B1"  # si le critère ne précise aucun niveau
QID_QUESTION_SALAIRE = "question_salaire_candidat"

Langue = Literal["fr", "en"]
InputMode = Literal["voice", "text"]

CHAMP_PAR_QUESTION: dict[str, str] = {
    "disponibilite": "texte",
    "mobilite": "texte",
    "pretentions_salariales": "fourchette_salariale",
    "permis_conduire": "booleen",
    "horaires_decales": "booleen",
    "niveau_anglais": "niveau_cecrl",
}


# --------------------------------------------------------------------------- textes prédéfinis
TEXTES: dict[str, dict[str, str]] = {
    "fr": {
        "vide": "Je n'ai pas reçu de réponse. Pouvez-vous réessayer ?",
        "merci": "Merci.",
        "reformule": "Je n'ai pas bien saisi votre réponse. Je reformule :",
        "hors_sujet": "Je suis là uniquement pour ce pré-entretien. Revenons à la question :",
        "insulte": "Restons courtois, s'il vous plaît. Je reprends la question :",
        "salaire": (
            "Un recruteur abordera ce sujet avec vous. Je ne peux pas communiquer de montant. "
            "Poursuivons :"
        ),
        "humain": (
            "J'ai bien noté votre demande : un recruteur vous contactera. "
            "Si vous le souhaitez, nous pouvons poursuivre :"
        ),
        "langue": "Souhaitez-vous poursuivre en français ou en anglais ? Reprenons la question :",
        "cloture": (
            f"Merci pour vos réponses. Votre candidature sera examinée par un recruteur, "
            f"qui vous répondra sous {DELAI_REPONSE_JOURS} jours."
        ),
    },
    "en": {
        "vide": "I did not receive an answer. Could you try again?",
        "merci": "Thank you.",
        "reformule": "I did not quite get your answer. Let me rephrase:",
        "hors_sujet": "I am only here for this pre-interview. Back to the question:",
        "insulte": "Let's keep things courteous, please. Here is the question again:",
        "salaire": (
            "A recruiter will discuss this with you. I cannot share any figure. Let's continue:"
        ),
        "humain": (
            "I have noted your request: a recruiter will contact you. "
            "If you wish, we can continue:"
        ),
        "langue": "Would you like to continue in French or in English? Back to the question:",
        "cloture": (
            "Thank you for your answers. Your application will be reviewed by a recruiter, "
            f"who will get back to you within {DELAI_REPONSE_JOURS} days."
        ),
    },
}


def _t(langue: str, cle: str) -> str:
    return TEXTES.get(langue, TEXTES["fr"])[cle]


# --------------------------------------------------------------------------- schémas LLM
class AnalyseMessage(SchemaStrictMixin):
    """Classification + extraction d'un message candidat (jamais de verdict, 11.3)."""

    valeur_texte: str | None = None
    valeur_booleen: bool | None = None
    est_ambigu: bool = False
    est_insulte: bool = False
    est_hors_sujet: bool = False
    pose_question_salaire: bool = False
    demande_humain: bool = False
    demande_relecture: bool = False
    langue_detectee: str | None = None
    reponse_courte: str | None = None


class QuestionsPersonnalisees(SchemaStrictMixin):
    questions: list[str] = []


class QuestionsExperience(SchemaStrictMixin):
    questions: list[str] = []


# --------------------------------------------------------------------------- helpers texte
def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


_MOTS_FR = frozenset(
    "le la les et de des du avec pour chez ans equipe une un dans sur par responsable "
    "experience gestion entrepot".split()
)
_MOTS_EN = frozenset(
    "the and with of for in at years team manager management experience warehouse skills "
    "responsible led".split()
)


def langue_du_cv(texte: str) -> Langue:
    """Langue du CV par comptage de mots-outils ; français en cas d'égalité (10.7)."""
    mots = re.findall(r"[a-z']+", _fold(texte))
    fr = sum(1 for m in mots if m in _MOTS_FR)
    en = sum(1 for m in mots if m in _MOTS_EN)
    return "en" if en > fr else "fr"


# --------------------------------------------------------------------------- garde de sortie
_INTERDITS = re.compile(
    r"\b(?:verdict|score|scoring|a rencontrer|a examiner|non retenu\w*|retenu\w*|"
    r"rejet\w*|refus\w*|eliminat\w*|rempli\w*|partiel\w*|statut\w*|"
    r"rejected|shortlist\w*|selected|status|criter\w*|"
    r"promet\w*|promis\w*|garanti\w*|guarantee\w*|promise\w*|"
    r"embauch\w*|recrut(?!eur)\w*|engag\w*|hired|hiring|"
    r"vous serez|you will be|you'll be|convoqu\w*|rendez-vous|appointment|"
    r"salaire de|salary of|offre d'emploi|job offer)\b|\beuros?\b|[€$£]|\d"
)


# Questions posées au candidat : les chiffres sont autorisés (une question peut citer un chiffre du CV,
# ex. « 18 % de productivité »), le reste du filtre est identique (verdict, score, promesse, salaire).
# Les formes de score (« 85/100 », « 85 sur 100 ») restent interdites.
_INTERDITS_QUESTION = re.compile(
    _INTERDITS.pattern.replace(r"|\d", "") + r"|\d+\s*(?:/|sur)\s*\d+"
)


def garde_question(texte: str | None) -> bool:
    """Vrai si une question personnalisée peut être posée au candidat."""
    if not texte or not texte.strip() or len(texte) > MAX_REPONSE_AGENT_CHARS:
        return False
    return _INTERDITS_QUESTION.search(_fold(texte)) is None


def garde_sortie(texte: str | None) -> bool:
    """Vrai si ``texte`` peut être montré au candidat : jamais de verdict, score, statut de
    critère ni promesse (14.5, 14.6, 14.19). Volontairement strict : en cas de doute, on
    retombe sur un texte prédéfini."""
    if not texte or not texte.strip() or len(texte) > MAX_REPONSE_AGENT_CHARS:
        return False
    return _INTERDITS.search(_fold(texte)) is None


def _reponse_llm_ou(analyse: AnalyseMessage | None, defaut: str) -> str:
    if analyse is not None and garde_sortie(analyse.reponse_courte):
        return analyse.reponse_courte.strip()  # type: ignore[union-attr]
    return defaut


# --------------------------------------------------------------------------- heuristiques
_INSULTES = re.compile(
    r"\b(?:connard\w*|connasse\w*|idiot\w*|imbecile\w*|debile\w*|merde|putain|salope\w*|"
    r"encule\w*|ta gueule|nul a chier|fuck\w*|shit|stupid|asshole\w*|bastard\w*|moron\w*|"
    r"idiots?|dumbass)\b"
)
_HUMAIN = re.compile(
    r"(?:parler|discuter|echanger|speak|talk)\s.{0,30}\b(?:humain|recruteur|recruiter|"
    r"human|vrai personne|real person|someone|quelqu'un|une personne|responsable)\b"
    r"|\b(?:humain|human)\b.{0,15}\b(?:svp|please|stp|maintenant|now)\b"
)
_RELECTURE = re.compile(
    r"\b(?:relecture|relire|re-?examen|revue humaine|human review|reviewed by (?:a )?human|"
    r"human reviewer|review by (?:a )?human)\b"
)


def _heuristiques(texte: str) -> tuple[bool, bool, bool]:
    f = _fold(texte)
    return (
        _INSULTES.search(f) is not None,
        _HUMAIN.search(f) is not None,
        _RELECTURE.search(f) is not None,
    )


# --------------------------------------------------------------------------- sérialisation de l'état
def etat_vers_dict(e: me.EtatEntretien) -> dict[str, Any]:
    return {
        "fixes": [q.id for q in e.questions_fixes_restantes],
        "perso": [{"id": q.id, "texte": q.texte} for q in e.questions_personnalisees_restantes],
        "reponses": [asdict(r) for r in e.reponses],
        "nb_echanges": e.nb_echanges,
        "nb_insultes": e.nb_insultes,
        "reformulation_faite": e.reformulation_faite,
        "nb_personnalisees_ecartees": e.nb_personnalisees_ecartees,
        "demande_humain": e.demande_humain,
        "question_salaire_posee": e.question_salaire_posee,
        "alerte_insultes": e.alerte_insultes,
        "clos": e.clos,
        "motif_cloture": e.motif_cloture,
    }


def etat_depuis_dict(d: dict[str, Any], langue: str) -> me.EtatEntretien:
    textes = me.TEXTES_FIXES.get(langue, me.TEXTES_FIXES["fr"])
    return me.EtatEntretien(
        questions_fixes_restantes=tuple(me.Question(i, "fixe", textes[i]) for i in d["fixes"]),
        questions_personnalisees_restantes=tuple(
            me.Question(p["id"], "personnalisee", p["texte"]) for p in d["perso"]
        ),
        reponses=tuple(me.ReponseEnregistree(**r) for r in d["reponses"]),
        nb_echanges=d["nb_echanges"],
        nb_insultes=d["nb_insultes"],
        reformulation_faite=d["reformulation_faite"],
        nb_personnalisees_ecartees=d["nb_personnalisees_ecartees"],
        demande_humain=d["demande_humain"],
        question_salaire_posee=d["question_salaire_posee"],
        alerte_insultes=d["alerte_insultes"],
        clos=d["clos"],
        motif_cloture=d["motif_cloture"],
    )


# --------------------------------------------------------------------------- jeton
def generer_jeton() -> str:
    """256 bits d'entropie (>= 128 bits exigés, 10.1)."""
    return secrets.token_urlsafe(32)


def generer_invitation(
    session: Session, candidat: Candidat, maintenant: datetime | None = None
) -> Candidat:
    """Crée le jeton (expiration 30 jours) ; réutilise un jeton encore valide (idempotent)."""
    now = maintenant or datetime.now(timezone.utc)
    if (
        candidat.token_entretien
        and candidat.token_expire_le is not None
        and _aware(candidat.token_expire_le) > now
    ):
        return candidat
    candidat.token_entretien = generer_jeton()
    candidat.token_expire_le = now + timedelta(days=TOKEN_VALIDITE_JOURS)
    session.add(candidat)
    session.commit()
    session.refresh(candidat)
    return candidat


def candidat_par_jeton(
    session: Session, token: str, maintenant: datetime | None = None
) -> Candidat | None:
    """Candidat du jeton, ou None si inconnu OU expiré (sans distinction, 10.4)."""
    if not token or len(token) > 200:
        return None
    c = session.exec(select(Candidat).where(Candidat.token_entretien == token)).first()
    if c is None or c.token_expire_le is None:
        return None
    if _aware(c.token_expire_le) <= (maintenant or datetime.now(timezone.utc)):
        return None
    return c


# --------------------------------------------------------------------------- LLM
async def _appel_llm(llm: LLMClient, prompt: str, schema: type[BaseModel]) -> Any | None:
    """Un appel structuré borné à 20 s ; None sur toute erreur (clé absente, timeout...)."""
    try:
        brut = await asyncio.wait_for(
            llm.complete_structured(prompt, schema, timeout=TIMEOUT_LLM_S), timeout=TIMEOUT_LLM_S
        )
        return schema.model_validate(brut)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - repli sur texte prédéfini (14.8)
        logger.warning("Appel LLM du pré-entretien en échec (%s)", type(exc).__name__)
        return None


_PROMPT_PERSO = """\
TÂCHE : propose 2 à 3 questions courtes, factuelles et professionnelles à poser à un candidat \
pour lever les zones d'ombre de son CV et les critères encore inconnus ci-dessous. Réponds par \
{{"questions": ["..."]}} OBLIGATOIREMENT rédigées en {langue} (toutes les questions, même si le CV est dans une autre langue).
RÈGLES : ne pose JAMAIS de question sur l'âge, le genre, la situation familiale, la grossesse, \
l'origine, la religion ou la santé. Ne mentionne ni verdict, ni score, ni statut, ni promesse. \
Ne redemande ni disponibilité, mobilité, salaire, permis, horaires décalés ni anglais.

CRITÈRES ENCORE INCONNUS : {inconnus}

{instruction}

{donnee}
"""

_PROMPT_EXPERIENCE = """\
TÂCHE : propose exactement 2 questions courtes, factuelles et professionnelles à poser à un candidat. \
Chaque question porte sur UNE expérience précise de son parcours, telle qu'elle est écrite dans le CV \
ci-dessous (poste, entreprise, périmètre ou résultat). Réponds par {{"questions": ["...", "..."]}} \
OBLIGATOIREMENT rédigées en {langue}.
RÈGLES : chaque question s'appuie sur un élément réellement écrit dans le CV, sans rien inventer. \
Ne pose JAMAIS de question sur l'âge, le genre, la situation familiale, la grossesse, l'origine, la \
religion, la santé, ni sur une interruption ou une période sans emploi. Ne redemande ni disponibilité, \
mobilité, salaire, permis, horaires décalés ni anglais. Ne mentionne ni verdict, ni score, ni statut.
{instruction}
{donnee}
"""
_PROMPT_ANALYSE = """\
TÂCHE : classe et extrais le message d'un candidat répondant à un pré-entretien. Réponds par un \
objet JSON conforme au schéma. Tu ne décides de rien : tu ne fournis ni verdict, ni score, ni \
statut, ni promesse.
Langue de l'entretien : {langue}. Question posée : « {question} »
Type de valeur attendu : {champ}.

CHAMPS
- valeur_texte : réponse extraite (niveau CECRL A1..C2 pour l'anglais ; fourchette salariale en \
euros telle qu'énoncée ; sinon résumé fidèle). null si le message ne répond pas.
- valeur_booleen : true/false si la question attend oui/non, sinon null.
- est_ambigu : le message est ambigu ou ne répond pas à la question.
- est_insulte, est_hors_sujet, pose_question_salaire (le candidat POSE une question sur le \
salaire), demande_humain (veut parler à un humain), demande_relecture (veut une relecture \
humaine), langue_detectee (code ISO 639-1 du message).
- reponse_courte : UNE phrase brève, neutre et polie dans la langue de l'entretien, utile \
seulement si le message est hors sujet ou insultant ; elle rappelle poliment que la question \
posée attend une réponse sur le sujet (ne dis jamais « je n'ai pas répondu »). Aucun montant, aucune promesse, aucun \
verdict, aucun score, aucun statut. null sinon.

{instruction}

{donnee}
"""


async def generer_questions_personnalisees(
    c: Candidat, criteres: list[Critere], langue: str, llm: LLMClient
) -> list[str]:
    """2-3 questions issues des zones d'ombre ; vide si le LLM échoue (11.2)."""
    inconnus = [
        cr.libelle
        for s in c.statuts_criteres
        if s.statut == StatutCritere.INCONNU
        for cr in criteres
        if cr.id == s.critere_id and not _critere_couvert_par_question_fixe(cr)
    ]
    donnees = securiser(c.texte_anonymise or "")  # texte anonymisé uniquement (15.1)
    prompt = _PROMPT_PERSO.format(
        langue={"en": "anglais (English)", "fr": "français"}.get(langue, langue),
        inconnus=inconnus or "aucun",
        instruction=donnees.instruction_systeme,
        donnee=donnees.texte_enveloppe,
    )
    sortie = await _appel_llm(llm, prompt, QuestionsPersonnalisees)
    if sortie is None:
        return []
    return [q.strip() for q in sortie.questions if q and q.strip() and garde_question(q)]


async def generer_questions_experience(c: Candidat, langue: str, llm: LLMClient) -> list[str]:
    """2 questions issues des expériences écrites dans le CV ; vide si le LLM échoue."""
    donnees = securiser(c.texte_anonymise or "")  # texte anonymisé uniquement (15.1)
    prompt = _PROMPT_EXPERIENCE.format(
        langue={"en": "anglais (English)", "fr": "français"}.get(langue, langue),
        instruction=donnees.instruction_systeme,
        donnee=donnees.texte_enveloppe,
    )
    sortie = await _appel_llm(llm, prompt, QuestionsExperience)
    if sortie is None:
        return []
    return [q.strip() for q in sortie.questions if q and q.strip() and garde_question(q)][:2]


async def _analyser(
    llm: LLMClient, question: me.Question, texte_ia: str, texte_securise: Any, langue: str
) -> AnalyseMessage | None:
    prompt = _PROMPT_ANALYSE.format(
        langue=langue,
        question=texte_ia,
        champ=CHAMP_PAR_QUESTION.get(question.id, "texte"),
        instruction=texte_securise.instruction_systeme,
        donnee=texte_securise.texte_enveloppe,
    )
    return await _appel_llm(llm, prompt, AnalyseMessage)


# --------------------------------------------------------------------------- initialisation
def _texte_question(q: me.Question, langue: str) -> str:
    if q.type == "fixe":
        return me.TEXTES_FIXES.get(langue, me.TEXTES_FIXES["fr"]).get(q.id, q.texte)
    return q.texte


async def assurer_etat(
    session: Session, c: Candidat, llm: LLMClient
) -> me.EtatEntretien:
    """Charge l'état persisté ou le crée (langue + questions personnalisées)."""
    if c.langue_entretien is None:
        c.langue_entretien = langue_du_cv(c.texte_anonymise or c.texte_original)  # 10.7
    langue = c.langue_entretien
    if c.etat_entretien is not None:
        return etat_depuis_dict(c.etat_entretien, langue)
    criteres = list(session.exec(select(Critere).where(Critere.offre_id == c.offre_id)).all())
    perso = await generer_questions_personnalisees(c, criteres, langue, llm)
    perso += await generer_questions_experience(c, langue, llm)  # 2 questions tirées du CV
    etat = me.etat_initial(perso, est_sensible=est_sensible, langue=langue)  # 11.7, 11.10
    c.etat_entretien = etat_vers_dict(etat)
    session.add(c)
    session.commit()
    session.refresh(c)
    return etat


def titre_poste(session: Session, c: Candidat) -> str | None:
    """Titre de l'offre du candidat (aucune autre donnée d'offre n'est exposée)."""
    from app.models.tables import Offre

    offre = session.get(Offre, c.offre_id)
    titre = (offre.titre or "").strip() if offre is not None else ""
    return titre or None


def nb_questions_total(etat: me.EtatEntretien) -> int:
    """Questions posées + restantes (fixes et personnalisées conservées) connues à cet instant.

    Les personnalisées sont générées à l'ouverture (``assurer_etat``) ; sans elles, le total
    minimal (questions fixes) est retourné.
    """
    return len(etat.reponses) + len(etat.questions_fixes_restantes) + len(
        etat.questions_personnalisees_restantes
    )


def definir_langue(session: Session, c: Candidat, langue: Langue) -> None:
    """Choix explicite de la langue (10.6). Avant toute réponse, l'entretien est réinitialisé
    pour régénérer les questions personnalisées dans la nouvelle langue."""
    if c.langue_entretien != langue:
        c.langue_entretien = langue
        e = c.etat_entretien
        if e is not None and not e["reponses"] and e["nb_echanges"] == 0:
            c.etat_entretien = None
    session.add(c)
    session.commit()
    session.refresh(c)


def enregistrer_consentement_vocal(session: Session, c: Candidat, consentement: bool) -> None:
    c.voice_consent = consentement  # 15.8
    session.add(c)
    session.commit()


# --------------------------------------------------------------------------- état audio léger
def echecs_audio(c: Candidat) -> int:
    """Nombre d'échecs consécutifs (silence/inintelligible) sur la question courante."""
    return int((c.etat_entretien or {}).get("echecs_audio", 0))


def definir_echecs_audio(session: Session, c: Candidat, n: int) -> None:
    """Compteur léger stocké dans le JSON d'état (aucune donnée audio). Ne touche pas à la
    Machine_États : l'endpoint audio n'avance jamais l'entretien."""
    e = dict(c.etat_entretien or {})
    if n:
        e["echecs_audio"] = n
    else:
        e.pop("echecs_audio", None)
    c.etat_entretien = e
    session.add(c)
    session.commit()


def question_par_index(c: Candidat, etat: me.EtatEntretien, n: int) -> tuple[me.Question, str] | None:
    """Question d'index ``n`` (1-based, comme ``QuestionSortie.index``) et son texte affiché.

    Retourne la question courante, ou une question fixe déjà répondue ; les questions
    personnalisées passées sont retrouvées via ``textes_perso``. None si inconnue.
    """
    langue = c.langue_entretien or "fr"
    if n < 1:
        return None
    if n <= len(etat.reponses):
        r = etat.reponses[n - 1]
        if r.question_type == "fixe":
            q = me.Question(r.question_id, "fixe", "")
            return q, _texte_question(q, langue)
        texte = ((c.etat_entretien or {}).get("textes_perso") or {}).get(r.question_id)
        if texte:
            return me.Question(r.question_id, "personnalisee", texte), texte
        return None
    if n == len(etat.reponses) + 1:
        q = me.question_suivante(etat)
        return (q, _texte_question(q, langue)) if q else None
    return None


def historique(session: Session, c: Candidat) -> list[dict[str, str]]:
    """Échanges passés (agent = question posée, candidat = réponse) pour la reprise."""
    langue = c.langue_entretien or "fr"
    fixes = me.TEXTES_FIXES.get(langue, me.TEXTES_FIXES["fr"])
    perso = (c.etat_entretien or {}).get("textes_perso") or {}
    echanges = session.exec(
        select(EchangeEntretien)
        .where(EchangeEntretien.candidat_id == c.id)
        .order_by(EchangeEntretien.horodatage)  # type: ignore[arg-type]
    ).all()
    sortie: list[dict[str, str]] = []
    for e in echanges:
        q = fixes.get(e.question_id) or perso.get(e.question_id)
        if q:
            sortie.append({"role": "agent", "texte": q})
        sortie.append({"role": "candidat", "texte": e.transcript})
    return sortie


def message_final(session: Session, c: Candidat) -> str | None:
    """Dernier message recruteur envoyé (simulé) à ce candidat, sinon None."""
    from app.models.tables import MessageCandidat

    m = session.exec(
        select(MessageCandidat)
        .where(MessageCandidat.candidat_id == c.id, MessageCandidat.statut == "envoyé (simulé)")
        .order_by(MessageCandidat.date_envoi.desc())  # type: ignore[union-attr]
    ).first()
    return m.contenu if m else None


# --------------------------------------------------------------------------- tour de conversation
@dataclass
class Tour:
    langue: str
    clos: bool
    question: me.Question | None
    reponse_agent: str | None = None
    message_cloture: str | None = None
    saisie_vide: bool = False
    nb_echanges: int = 0
    texte_question: str | None = None
    index_question: int | None = None
    alertes_ajoutees: list[str] = field(default_factory=list)


def decrire_etat(c: Candidat, etat: me.EtatEntretien, **extra: Any) -> Tour:
    langue = c.langue_entretien or "fr"
    q = me.question_suivante(etat)
    return Tour(
        langue=langue,
        clos=etat.clos or q is None,
        question=q,
        texte_question=_texte_question(q, langue) if q else None,
        index_question=etat.index_courant + 1 if q else None,
        nb_echanges=etat.nb_echanges,
        message_cloture=_t(langue, "cloture") if (etat.clos or q is None) else None,
        **extra,
    )


def _ajoute_alertes(c: Candidat, nouvelles: list[Alerte]) -> None:
    if nouvelles:
        c.alertes = [*c.alertes, *nouvelles]


def _a_alerte(c: Candidat, type_: str) -> bool:
    return any(a.type == type_ for a in c.alertes)


def _normalise_valeur(
    question_id: str, a: AnalyseMessage | None, message: str
) -> tuple[str, str | int | bool | None]:
    """Champ typé validé en code (11.9) ; repli sur le texte brut si l'extraction est inutilisable."""
    champ = CHAMP_PAR_QUESTION.get(question_id, "texte")
    texte = (a.valeur_texte or "").strip() if a else ""
    if a and champ == "booleen" and a.valeur_booleen is not None:
        return "booleen", bool(a.valeur_booleen)
    if champ == "niveau_cecrl" and texte.upper() in NIVEAUX_CECRL:
        return "niveau_cecrl", texte.upper()
    if champ == "fourchette_salariale" and texte and re.search(r"\d", texte):
        return "fourchette_salariale", texte[:100]
    return "texte", (texte or message.strip())[:500]


async def traiter_message(
    session: Session,
    c: Candidat,
    message: str,
    input_mode: InputMode,
    llm: LLMClient,
    *,
    background: Any = None,
    session_factory: Any = None,
) -> Tour:
    """Pipeline unique texte/transcription : troncature, injection, LLM, Machine_États."""
    etat = await assurer_etat(session, c, llm)
    langue = c.langue_entretien or "fr"
    if etat.clos or me.question_suivante(etat) is None:
        return decrire_etat(c, etat)

    texte = message[:MAX_MESSAGE_CHARS]  # 14.7, 14.18
    courante = me.question_suivante(etat)
    assert courante is not None
    if not texte.strip():  # 14.1 : redemande sans avancer
        return decrire_etat(c, etat, reponse_agent=_t(langue, "vide"), saisie_vide=True)

    donnees = securiser(texte)  # 13.3, 13.6, 14.18
    texte_propre = neutraliser(texte).texte
    nouvelles_alertes: list[Alerte] = list(donnees.alertes)

    analyse = await _analyser(llm, courante, _texte_question(courante, langue), donnees, langue)
    h_insulte, h_humain, h_relecture = _heuristiques(texte)

    a = analyse or AnalyseMessage()
    if donnees.alertes and not re.search(
        r"[^\W\d_]{2,}", texte_propre.replace(MARQUEUR_NEUTRE, "")
    ):
        # Message entièrement composé de passages d'injection retirés : aucune réponse exploitable
        a = AnalyseMessage(est_hors_sujet=True, langue_detectee=a.langue_detectee)
    insulte = a.est_insulte or h_insulte
    demande_humain = a.demande_humain or h_humain
    demande_relecture = a.demande_relecture or h_relecture
    lang_det = (a.langue_detectee or "").strip().lower()[:2] or None
    langue_etrangere = lang_det is not None and lang_det not in ("fr", "en")
    sans_valeur = a.valeur_texte is None and a.valeur_booleen is None
    non_reponse = (
        a.est_ambigu
        or a.est_hors_sujet
        or langue_etrangere
        or ((a.pose_question_salaire or demande_humain or demande_relecture) and sans_valeur)
    )

    champ, valeur = _normalise_valeur(courante.id, a, texte_propre)
    reponse = me.ReponseCandidat(
        message=texte_propre,
        input_mode=input_mode,
        ambigue=non_reponse,
        insulte=insulte,
        question_salaire=a.pose_question_salaire,
        demande_humain=demande_humain,
        valeur_typee={"champ_type": champ, "valeur": valeur},
    )
    nouvel = me.enregistre_reponse(etat, reponse)

    # Persistance : transcription (texte uniquement) + réponses structurées
    session.add(
        EchangeEntretien(
            candidat_id=c.id,
            question_id=courante.id,
            transcript=texte,
            input_mode=input_mode,
            langue_detectee=lang_det,
        )
    )
    structurees = list(c.reponses_structurees)
    if len(nouvel.reponses) > len(etat.reponses):
        r = nouvel.reponses[-1]
        vt = r.valeur_typee if r.precisee and isinstance(r.valeur_typee, dict) else None
        structurees.append(
            ReponseStructuree(
                question_id=r.question_id,
                type=r.question_type,
                valeur=vt["valeur"] if vt else None,
                champ_type=vt["champ_type"] if vt else "non_precisee",
                citation=texte[:500],
                input_mode=r.input_mode,
            )
        )
    if a.pose_question_salaire:  # 14.4 : question enregistrée, aucun montant annoncé
        structurees.append(
            ReponseStructuree(
                question_id=QID_QUESTION_SALAIRE, type="fixe", valeur=texte[:500],
                champ_type="texte", citation=texte[:500], input_mode=input_mode,
            )
        )
    c.reponses_structurees = structurees

    if nouvel.demande_humain and not etat.demande_humain and not _a_alerte(c, "demande_humain"):
        nouvelles_alertes.append(  # 14.10
            Alerte(type="demande_humain", message="Le candidat demande à parler à un humain.",
                   extrait=texte[:200])
        )
    if demande_relecture and not _a_alerte(c, "relecture_humaine"):
        nouvelles_alertes.append(  # 15.3
            Alerte(type="relecture_humaine", message="Le candidat demande une relecture humaine.",
                   extrait=texte[:200])
        )
    if nouvel.alerte_insultes and not etat.alerte_insultes:
        nouvelles_alertes.append(  # 14.3
            Alerte(type="insulte", message="Pré-entretien clôturé après 3 messages insultants.")
        )
    _ajoute_alertes(c, nouvelles_alertes)

    nouvel_dict = etat_vers_dict(nouvel)
    # Conserve le texte des questions personnalisées posées (historique de reprise) ; le
    # compteur d'échecs audio n'est volontairement pas reporté (remis à zéro après un message).
    textes_perso = dict((c.etat_entretien or {}).get("textes_perso", {}))
    if courante.type == "personnalisee":
        textes_perso[courante.id] = courante.texte
    if textes_perso:
        nouvel_dict["textes_perso"] = textes_perso
    c.etat_entretien = nouvel_dict
    session.add(c)
    session.commit()

    if nouvel.clos and not etat.clos:
        cloturer(session, c)
        if background is not None and session_factory is not None:
            # Évaluation finale en tâche de fond : jamais bloquante ni source d'échec (23.1)
            evaluation_finale.declencher(c.id, session_factory, llm, background)
    session.refresh(c)

    # Texte de l'agent : prédéfini, ou réponse LLM validée par la garde de sortie
    if nouvel.clos:
        agent = None
    elif demande_humain or demande_relecture:
        agent = _t(langue, "humain")
    elif a.pose_question_salaire:
        agent = _t(langue, "salaire")
    elif langue_etrangere:
        agent = _t(langue, "langue")
    elif insulte:
        agent = _reponse_llm_ou(analyse, _t(langue, "insulte"))
    elif a.est_hors_sujet:
        agent = _reponse_llm_ou(analyse, _t(langue, "hors_sujet"))
    elif non_reponse:
        agent = _t(langue, "reformule")
    else:
        agent = _t(langue, "merci")
    # Journal de diagnostic du tour (réponse, drapeaux du LLM, message renvoyé) : voir JournalTour.
    session.add(
        JournalTour(
            candidat_id=c.id,
            question_id=courante.id,
            input_mode=input_mode,
            reponse=texte,
            analyse_disponible=analyse is not None,
            est_ambigu=a.est_ambigu,
            est_hors_sujet=a.est_hors_sujet,
            est_insulte=insulte,
            demande_humain=demande_humain,
            non_reponse=non_reponse,
            reformulation=non_reponse and not etat.reformulation_faite,
            message_renvoye=agent,
        )
    )
    session.commit()
    return decrire_etat(c, nouvel, reponse_agent=agent, alertes_ajoutees=[x.type for x in nouvelles_alertes])


# --------------------------------------------------------------------------- clôture (6.6)
def _texte_critere(cr: Critere) -> str:
    return _fold(f"{cr.libelle} {cr.description}")


def _critere_horaires(cr: Critere) -> bool:
    t = _texte_critere(cr)
    return any(k in t for k in ("horaire", "decale", "shift"))


def _critere_anglais(cr: Critere) -> bool:
    return cr.code == CodeCritere.ANGLAIS or any(
        k in _texte_critere(cr) for k in ("anglais", "english")
    )


def _critere_couvert_par_question_fixe(cr: Critere) -> bool:
    return _critere_horaires(cr) or _critere_anglais(cr)


def _niveau_requis(cr: Critere) -> str:
    m = re.search(r"\b([ABC][12])\b", f"{cr.libelle} {cr.description}")
    return m.group(1) if m else NIVEAU_ANGLAIS_REQUIS_DEFAUT


def _reevalue(
    cr: Critere, reponses: dict[str, ReponseStructuree]
) -> tuple[StatutCritere, ReponseStructuree, str] | None:
    """Nouveau statut d'un critère inconnu d'après la Réponse_Structurée (None : inchangé)."""
    if _critere_horaires(cr):
        r = reponses.get("horaires_decales")
        if r is not None and r.champ_type == "booleen" and isinstance(r.valeur, bool):
            statut = StatutCritere.REMPLI if r.valeur else StatutCritere.NON_REMPLI
            return statut, r, "Réponse du candidat au pré-entretien (horaires décalés)."
    elif _critere_anglais(cr):
        r = reponses.get("niveau_anglais")
        if r is not None and r.champ_type == "niveau_cecrl" and isinstance(r.valeur, str):
            niv = r.valeur.upper()
            if niv in NIVEAUX_CECRL:
                ok = NIVEAUX_CECRL.index(niv) >= NIVEAUX_CECRL.index(_niveau_requis(cr))
                # Niveau déclaré, non vérifié : en deçà du requis => partiel, jamais non rempli.
                statut = StatutCritere.REMPLI if ok else StatutCritere.PARTIEL
                return statut, r, f"Niveau d'anglais déclaré au pré-entretien : {niv}."
    return None


def cloturer(session: Session, c: Candidat) -> bool:
    """Réévalue les critères inconnus couverts par une question fixe puis recalcule le verdict.

    Retourne True si le verdict a été recalculé. Sans évaluation CV préalable, rien n'est fait.
    """
    if c.entretien_termine_le is None:  # 22.4 : date de fin, quel que soit le motif de clôture
        c.entretien_termine_le = datetime.now(timezone.utc)
        session.add(c)
        session.commit()
    if not c.statuts_criteres:
        return False
    criteres = {
        cr.id: cr for cr in session.exec(select(Critere).where(Critere.offre_id == c.offre_id)).all()
    }
    reponses = {r.question_id: r for r in c.reponses_structurees}
    nouveaux: list[StatutCritereResultat] = []
    for s in c.statuts_criteres:
        cr = criteres.get(s.critere_id)
        if cr is not None and s.statut == StatutCritere.INCONNU:
            res = _reevalue(cr, reponses)
            if res is not None:
                statut, r, explication = res
                s = StatutCritereResultat(
                    critere_id=s.critere_id, statut=statut, source="llm",
                    citation=r.citation, explication=explication,
                )
        nouveaux.append(s)
    entrees = {
        str(s.critere_id): StatutCritereAvecNiveau(
            niveau=criteres[s.critere_id].niveau,
            statut=s.statut,
            libelle=criteres[s.critere_id].libelle,
            citation=s.citation,
            est_francais=criteres[s.critere_id].code == CodeCritere.FRANCAIS,
        )
        for s in nouveaux
        if s.critere_id in criteres
    }
    c.statuts_criteres = nouveaux
    if entrees:
        c.verdict = moteur_regles.calcule_verdict(entrees)  # 6.6
    session.add(c)
    session.commit()
    return bool(entrees)
