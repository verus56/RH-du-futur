"""ServiceMessaging (tâche 13.1, 20.4 ; exigences 9.2-9.9, 9.14, 12.2-12.5, 12.8, 15.5, 25.8).

- ``generer_brouillon_decision`` crée le brouillon du Message_Candidat final.
- Le brouillon est modifiable, puis ``envoyer_message`` fixe « envoyé (simulé) » et la date
  immédiatement (confirmation individuelle, y compris pour un refus). Aucun envoi automatique.
- ``selectionner_pour_entretien`` : alias interne de la sélection pour entretien (seed, tests).
- Le prompt ne contient que les données du candidat concerné (aucun autre candidat).
- Si le LLM échoue, un gabarit prédéfini FR/EN garantit une réponse au candidat (12.3).
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel
from sqlmodel import Session, select

from app.models.enums import StatutCritere
from app.models.schema_strict import SchemaStrictMixin
from app.models.tables import ActionRecruteur, Candidat, Critere, MessageCandidat
from app.services import service_entretien as svc
from app.services.llm_client import LLMClient

logger = logging.getLogger(__name__)

STATUT_ENVOYE = "envoyé (simulé)"
TIMEOUT_LLM_S = 20.0
MAX_CHARS = 3000

MOTIF_GENERIQUE = {
    "fr": "votre profil ne correspond pas, à ce stade, aux exigences principales du poste",
    "en": "your profile does not, at this stage, match the main requirements of the role",
}

_RELECTURE = re.compile(r"relecture|relire|human review|reviewed by a human|review by a human",
                        re.IGNORECASE)

GABARITS = {
    "refuser": {
        "fr": (
            "Bonjour,\n\nMerci d'avoir candidaté à ce poste et du temps que vous y avez consacré. "
            "Après étude de votre candidature, nous ne pouvons pas y donner suite : {motif}.\n\n"
            "Si vous souhaitez que votre dossier fasse l'objet d'une relecture humaine, répondez "
            "simplement à ce message et un recruteur réexaminera votre candidature.\n\n"
            "Nous vous souhaitons plein succès dans vos recherches.\n\nCordialement,\nL'équipe recrutement"
        ),
        "en": (
            "Hello,\n\nThank you for applying for this position and for the time you invested. "
            "After reviewing your application, we are unable to move forward: {motif}.\n\n"
            "If you would like your application to get a human review, simply reply to this "
            "message and a recruiter will look at it again.\n\n"
            "We wish you every success in your search.\n\nBest regards,\nThe recruitment team"
        ),
    },
    "accepter": {
        "fr": (
            "Bonjour,\n\nNous vous remercions pour votre candidature et pour le temps consacré au "
            "pré-entretien. Nous avons le plaisir de vous informer que nous souhaitons poursuivre "
            "avec vous. Un recruteur vous contactera très prochainement pour convenir de la suite.\n\n"
            "Cordialement,\nL'équipe recrutement"
        ),
        "en": (
            "Hello,\n\nThank you for your application and for the time you spent on the "
            "pre-interview. We are pleased to let you know that we would like to move forward with "
            "you. A recruiter will contact you very shortly to arrange the next steps.\n\n"
            "Best regards,\nThe recruitment team"
        ),
    },
    "inviter": {
        "fr": (
            "Bonjour,\n\nMerci pour votre candidature. Votre profil a retenu notre attention et nous "
            "souhaitons poursuivre l'échange avec vous.{suite}\n\n"
            "N'hésitez pas à répondre à ce message pour toute question.\n\n"
            "Cordialement,\nL'équipe recrutement"
        ),
        "en": (
            "Hello,\n\nThank you for your application. Your profile caught our attention and we "
            "would like to continue the conversation with you.{suite}\n\n"
            "Feel free to reply to this message with any question.\n\n"
            "Best regards,\nThe recruitment team"
        ),
    },
}
SUITE_LIEN = {
    "fr": " Prochaine étape : un court pré-entretien à passer quand vous le souhaitez, depuis "
          "votre mobile, via ce lien personnel : {lien}",
    "en": " Next step: a short pre-interview you can take whenever you like, from your phone, "
          "via this personal link: {lien}",
}
SUITE_RDV = {
    "fr": " Un recruteur reviendra vers vous très prochainement pour convenir d'un rendez-vous.",
    "en": " A recruiter will get back to you shortly to arrange a meeting.",
}
RELECTURE_PHRASE = {
    "fr": "\n\nVous pouvez demander une relecture humaine de votre candidature en répondant à ce message.",
    "en": "\n\nYou may request a human review of your application by replying to this message.",
}


class MessageGenere(SchemaStrictMixin):
    texte: str


_INTERDITS_DECISION = re.compile(
    r"verdict|\bscor\w*|recommand\w*|recommend\w*|a rencontrer|a examiner|non retenu\w*|"
    r"niveau de confiance|confidence level|\d+\s*/\s*100|\d+\s*%",
    re.IGNORECASE,
)


def message_decision_valide(texte: str) -> bool:
    """Garde de contenu : le message final ne doit citer ni score, ni recommandation, ni verdict."""
    import unicodedata

    plat = "".join(
        ch for ch in unicodedata.normalize("NFKD", texte) if not unicodedata.combining(ch)
    )
    return _INTERDITS_DECISION.search(plat) is None


_CHAMP_VIDE = re.compile(r"\[[^\]\n]{1,60}\]|\{[^}\n]{1,60}\}|<[^>\n]{1,60}>")


def _sans_accents(texte: str) -> str:
    import unicodedata

    return "".join(
        ch for ch in unicodedata.normalize("NFKD", texte) if not unicodedata.combining(ch)
    ).lower()


def noms_candidat(c: Candidat) -> frozenset[str]:
    """Mots (>= 3 lettres, sans accents) du nom de fichier du candidat, sans extension."""
    stem = (c.nom_fichier or "").rsplit(".", 1)[0]
    return frozenset(w for w in re.split(r"[^a-z]+", _sans_accents(stem)) if len(w) >= 3)


def message_hors_noms_et_champs(texte: str, autres_noms: frozenset[str]) -> bool:
    """Vrai si le message ne cite aucun autre candidat et ne contient aucun champ à remplir."""
    if _CHAMP_VIDE.search(texte):
        return False
    mots = set(re.split(r"[^a-z]+", _sans_accents(texte)))
    return not (mots & autres_noms)


def noms_autres_candidats(session: Session, c: Candidat) -> frozenset[str]:
    autres: set[str] = set()
    for o in session.exec(select(Candidat).where(Candidat.offre_id == c.offre_id,
                                                  Candidat.id != c.id)):
        autres |= noms_candidat(o)
    return frozenset(autres - noms_candidat(c))


def decision_envoyable(session: Session, c: Candidat, texte: str) -> bool:
    """Revalidation à la confirmation d'envoi (un texte édité ne doit rien divulguer)."""
    return message_decision_valide(texte) and message_hors_noms_et_champs(
        texte, noms_autres_candidats(session, c)
    )


# --------------------------------------------------------------------------- helpers
def langue_message(c: Candidat) -> str:
    """Langue de l'entretien, sinon langue du CV."""
    if c.langue_entretien:
        return c.langue_entretien
    return svc.langue_du_cv(c.texte_anonymise or c.texte_original or "")


def lien_candidat(c: Candidat) -> str | None:
    return f"/entretien/{c.token_entretien}" if c.token_entretien else None


def _preentretien_fait(session: Session, c: Candidat) -> bool:
    from app.models.tables import EchangeEntretien

    return session.exec(
        select(EchangeEntretien.id).where(EchangeEntretien.candidat_id == c.id)
    ).first() is not None


def motifs_factuels(session: Session, c: Candidat, langue: str) -> list[str]:
    """Motifs tirés de l'évaluation du seul candidat : motif principal + critères non remplis."""
    motifs: list[str] = []
    if c.verdict and c.verdict.motif_principal.strip():
        motifs.append(c.verdict.motif_principal.strip().rstrip("."))
    libelles = {
        cr.id: cr.libelle for cr in session.exec(select(Critere).where(Critere.offre_id == c.offre_id))
    }
    for s in c.statuts_criteres:
        if s.statut == StatutCritere.NON_REMPLI and s.critere_id in libelles:
            tete = libelles[s.critere_id]
            if s.explication:
                motifs.append(f"{tete} : {s.explication.strip().rstrip('.')}")
            else:
                motifs.append(tete)
    return motifs or [MOTIF_GENERIQUE.get(langue, MOTIF_GENERIQUE["fr"])]


def _gabarit(type_: str, langue: str, *, motifs: list[str], lien: str | None, rdv: bool) -> str:
    modele = GABARITS[type_].get(langue, GABARITS[type_]["fr"])
    if type_ == "refuser":
        return modele.format(motif="; ".join(motifs[:2]))
    if type_ == "accepter":
        return modele
    if lien and not rdv:
        suite = SUITE_LIEN.get(langue, SUITE_LIEN["fr"]).format(lien=lien)
    else:
        suite = SUITE_RDV.get(langue, SUITE_RDV["fr"])
    return modele.format(suite=suite)


def _prompt(type_: str, langue: str, motifs: list[str], lien: str | None, rdv: bool) -> str:
    nom_langue = "français" if langue == "fr" else "English"
    if type_ == "refuser":
        consigne = (
            "Rédige un message de refus poli, factuel et bienveillant. Mentionne au moins un des "
            "motifs ci-dessous, sans promesse. Propose une demande de relecture humaine."
        )
    elif type_ == "accepter":
        consigne = (
            "Rédige un message poli et chaleureux annonçant au candidat que nous souhaitons "
            "poursuivre avec lui ; un recruteur le contactera pour la suite. Aucune promesse "
            "d'embauche, aucun salaire, aucune mention de score, de recommandation ou de verdict."
        )
    else:
        consigne = (
            "Rédige un message d'invitation à l'étape suivante, poli et chaleureux, sans promesse "
            "d'embauche. "
            + (f"Inclus exactement ce lien personnel de pré-entretien : {lien}" if lien and not rdv
               else "Indique qu'un recruteur proposera un rendez-vous.")
        )
    motifs_txt = "\n".join(f"- {m}" for m in motifs)
    return (
        f"{consigne}\nLangue du message : {nom_langue}.\n"
        "Interdits : citer d'autres candidats, des scores internes ou des comparaisons.\n"
        "Reste factuel : n'invente aucun compliment, aucun échange ni entretien passé, aucun détail "
        "absent des motifs ; ne contredis pas les motifs. Laisse les formules d'adresse et de "
        "signature génériques (« Bonjour », « Cordialement, l'équipe recrutement ») sans "
        "crochets ni champs à remplir.\n"
        f"Motifs factuels (ce candidat uniquement) :\n{motifs_txt}\n"
        'Réponds en JSON : {"texte": "<message complet>"}.'
    )


async def _generer_texte(
    type_: str, langue: str, motifs: list[str], lien: str | None, rdv: bool, llm: LLMClient,
    autres_noms: frozenset[str] = frozenset(),
) -> str:
    texte: str | None = None
    try:
        brut = await asyncio.wait_for(
            llm.complete_structured(_prompt(type_, langue, motifs, lien, rdv), MessageGenere,
                                    timeout=TIMEOUT_LLM_S),
            timeout=TIMEOUT_LLM_S,
        )
        texte = MessageGenere.model_validate(brut).texte.strip()
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - repli sur le gabarit (12.3)
        logger.warning("Génération du message par LLM échouée (%s) : gabarit utilisé.",
                       type(exc).__name__)
    if not texte or len(texte) > MAX_CHARS:
        return _gabarit(type_, langue, motifs=motifs, lien=lien, rdv=rdv)
    if type_ in ("accepter", "refuser") and not (
        message_decision_valide(texte) and message_hors_noms_et_champs(texte, autres_noms)
    ):
        logger.warning("Message de décision rejeté par la garde de contenu : gabarit utilisé.")
        return _gabarit(type_, langue, motifs=motifs, lien=lien, rdv=rdv)
    if type_ == "refuser" and not _RELECTURE.search(texte):
        texte += RELECTURE_PHRASE.get(langue, RELECTURE_PHRASE["fr"])
    if type_ == "inviter" and lien and not rdv and lien not in texte:
        texte += "\n\n" + lien
    return texte


# --------------------------------------------------------------------------- API du service
def messages_non_envoyes(session: Session, candidat_id) -> list[MessageCandidat]:
    return list(
        session.exec(
            select(MessageCandidat).where(
                MessageCandidat.candidat_id == candidat_id, MessageCandidat.statut != STATUT_ENVOYE
            )
        ).all()
    )


def selectionner_pour_entretien(
    session: Session, c: Candidat, maintenant: datetime | None = None
) -> Candidat:
    """Alias INTERNE (non exposé dans l'API) équivalent à la sélection pour entretien (22.1).

    Pose la date de sélection si absente et génère le Lien_Candidat (idempotent tant que
    le jeton est valide). Utilisé par le Script_Seed et les tests ; aucun message n'est créé.
    """
    now = maintenant or datetime.now(timezone.utc)
    if c.selection_entretien_le is None:
        c.selection_entretien_le = now
        session.add(c)
        session.commit()
        session.refresh(c)
    return svc.generer_invitation(session, c, now)


class MessageDejaEnvoye(Exception):
    pass


def modifier_message(session: Session, msg: MessageCandidat, contenu: str) -> MessageCandidat:
    if msg.statut == STATUT_ENVOYE:
        raise MessageDejaEnvoye()
    msg.contenu = contenu
    session.add(msg)
    session.commit()
    session.refresh(msg)
    return msg


def envoyer_message(session: Session, msg: MessageCandidat) -> MessageCandidat:
    """Confirmation d'envoi : « envoyé (simulé) » et date immédiats (9.3, 9.9)."""
    if msg.statut == STATUT_ENVOYE:
        return msg
    msg.statut = STATUT_ENVOYE
    msg.date_envoi = datetime.now(timezone.utc)
    session.add(msg)
    session.commit()
    session.refresh(msg)
    logger.info("Message %s au candidat %s : envoyé (simulé)", msg.id, msg.candidat_id)
    return msg


def refus_en_attente(session: Session, candidat_id) -> bool:
    return session.exec(
        select(MessageCandidat.id).where(
            MessageCandidat.candidat_id == candidat_id, MessageCandidat.statut == "en_attente"
        )
    ).first() is not None



# --------------------------------------------------------------------------- Décision_Finale (25)
async def generer_brouillon_invitation(
    session: Session, c: Candidat, llm: LLMClient
) -> MessageCandidat:
    """Crée le brouillon du mail d'invitation au pré-entretien (après « Sélectionner pour entretien »).

    Contient le Lien_Candidat. Comme les refus, le brouillon est modifiable et n'est envoyé (simulé)
    qu'après confirmation du recruteur. Aucune décision n'est enregistrée par ce message.
    """
    langue = langue_message(c)
    texte = await _generer_texte("inviter", langue, [], lien_candidat(c), False, llm,
                                 noms_autres_candidats(session, c))
    for ancien in messages_non_envoyes(session, c.id):  # un seul brouillon d'invitation actif
        if ancien.type_decision == "inviter":
            session.delete(ancien)
    msg = MessageCandidat(candidat_id=c.id, contenu=texte, statut="brouillon", type_decision="inviter")
    session.add(msg)
    session.commit()
    session.refresh(msg)
    return msg


async def generer_brouillon_decision(
    session: Session, c: Candidat, type_: Literal["accepter", "refuser"], llm: LLMClient
) -> MessageCandidat:
    """Crée le brouillon du Message_Candidat final. N'enregistre AUCUNE décision (25.x).

    Langue : celle du pré-entretien, sinon celle du CV. Repli sur gabarit si le LLM échoue ou si
    le texte cite un score, une recommandation ou un verdict.
    """
    langue = langue_message(c)
    motifs: list[str] = []
    if type_ == "refuser":
        motifs = [m for m in motifs_factuels(session, c, langue) if message_decision_valide(m)]
        motifs = motifs or [MOTIF_GENERIQUE.get(langue, MOTIF_GENERIQUE["fr"])]
    texte = await _generer_texte(type_, langue, motifs, None, True, llm,
                                 noms_autres_candidats(session, c))
    for ancien in messages_non_envoyes(session, c.id):  # un seul brouillon de décision actif
        if ancien.type_decision != "inviter":  # le mail d'invitation a son propre brouillon
            session.delete(ancien)
    msg = MessageCandidat(
        candidat_id=c.id, contenu=texte, statut="brouillon", type_decision=type_
    )
    session.add(msg)
    session.commit()
    session.refresh(msg)
    return msg


def enregistrer_decision(
    session: Session, c: Candidat, msg: MessageCandidat, maintenant: datetime | None = None
) -> None:
    """Enregistre la Décision_Finale à la confirmation d'envoi du message (idempotent)."""
    if msg.type_decision is None or c.decision_finale_message_id == msg.id:
        return
    now = maintenant or datetime.now(timezone.utc)
    c.decision_finale = msg.type_decision
    c.decision_finale_le = now
    c.decision_finale_message_id = msg.id
    session.add(c)
    session.add(ActionRecruteur(candidat_id=c.id, type="decision_finale", date=now))
    session.commit()
    session.refresh(c)
