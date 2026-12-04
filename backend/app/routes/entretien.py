"""Routes du pré-entretien (tâche 9.3 ; exigences 10.1-10.8, 11.x, 14.x, 15.3, 15.8, 16.6).

- (Le Lien_Candidat est généré par ``POST /api/candidats/{id}/selection-entretien``.)
- ``GET  /api/entretien/{token}`` : accueil / reprise ; 404 générique si jeton inconnu ou expiré.
- ``POST /api/entretien/{token}/messages`` : point d'entrée unique du pipeline texte
  (texte saisi ou transcription confirmée ; ``input_mode`` = simple métadonnée).
- ``POST /api/entretien/{token}/langue`` : choix de la langue FR/EN.
- ``POST /api/entretien/{token}/consentement-vocal`` : enregistre le consentement vocal (15.8).

Les routes audio (STT/TTS) sont construites dans la tâche 10 et réutilisent ces fonctions.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Response, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlmodel import Session

from app.config import load_settings
from app.db import get_session
from app.models.tables import Candidat
from app.services import machine_etats as me
from app.services import service_entretien as svc
from app.services.audio_service import (
    MAX_AUDIO_BYTES,
    AudioInvalidError,
    AudioService,
    AudioTooLargeError,
    NormalisationError,
)
from app.services.llm_client import (
    AudioUnavailableError,
    LLMClient,
    LLMError,
    TTSUnavailableError,
    get_llm_client,
)
from app.services.tts_service import TTSService

router = APIRouter(tags=["entretien"])

DETAIL_404 = "Lien invalide ou expiré."


class QuestionSortie(BaseModel):
    id: str
    type: Literal["fixe", "personnalisee"]
    texte: str
    index: int


class HistoriqueItem(BaseModel):
    role: Literal["candidat", "agent"]
    texte: str


class TranscriptionSortie(BaseModel):
    transcript: str
    langue_detectee: str | None
    statut: Literal["ok", "silence", "inintelligible"]
    relancer: bool  # première défaillance : demander de répéter
    propose_mode_texte: bool
    propose_langue: bool  # langue détectée hors FR/EN : proposer de poursuivre en FR ou EN
    message: str | None = None


class EntretienSortie(BaseModel):
    langue: Literal["fr", "en"]
    clos: bool
    question: QuestionSortie | None
    nb_echanges: int
    mode_vocal_disponible: bool
    voice_consent: bool | None
    message_cloture: str | None = None
    # Additifs (rétrocompatibles) : reprise de l'historique et message final du recruteur
    message_final: str | None = None
    historique: list[HistoriqueItem] = []
    titre_poste: str | None = None
    nb_questions_total: int | None = None


class TourSortie(EntretienSortie):
    reponse_agent: str | None = None
    saisie_vide: bool = False


class MessageEntree(BaseModel):
    message: str = ""
    input_mode: Literal["voice", "text"] = "text"


class LangueEntree(BaseModel):
    langue: Literal["fr", "en"]


class ConsentementEntree(BaseModel):
    consentement: bool


def _candidat_par_jeton_ou_404(session: Session, token: str) -> Candidat:
    c = svc.candidat_par_jeton(session, token)
    if c is None:
        raise HTTPException(status_code=404, detail=DETAIL_404)
    return c


def _meta(session: Session, c: Candidat) -> dict:
    """titre_poste + nb_questions_total (additifs), joints à toutes les sorties d'état pour
    que le client conserve ces valeurs quand il remplace son état par une réponse de POST."""
    total = None
    if c.etat_entretien is not None:
        total = svc.nb_questions_total(
            svc.etat_depuis_dict(c.etat_entretien, c.langue_entretien or "fr")
        )
    return {"titre_poste": svc.titre_poste(session, c), "nb_questions_total": total}


def _sortie(c: Candidat, tour: svc.Tour, *, avec_tour: bool = False) -> dict:
    q = tour.question
    base = {
        "langue": tour.langue,
        "clos": tour.clos,
        "question": (
            QuestionSortie(id=q.id, type=q.type, texte=tour.texte_question or q.texte,
                           index=tour.index_question or 1)
            if q is not None and not tour.clos
            else None
        ),
        "nb_echanges": tour.nb_echanges,
        "mode_vocal_disponible": load_settings().llm_available,  # clé API présente (10.x, 16.10)
        "voice_consent": c.voice_consent,
        "message_cloture": tour.message_cloture,
    }
    if avec_tour:
        base["reponse_agent"] = tour.reponse_agent
        base["saisie_vide"] = tour.saisie_vide
    return base


@router.get("/api/entretien/{token}", response_model=EntretienSortie)
async def ouvrir_entretien(
    token: str,
    session: Session = Depends(get_session),
    llm: LLMClient = Depends(get_llm_client),
) -> EntretienSortie:
    """Ouvre le pré-entretien d'un candidat à partir de son lien personnel."""
    c = _candidat_par_jeton_ou_404(session, token)
    etat = await svc.assurer_etat(session, c, llm)
    sortie = _sortie(c, svc.decrire_etat(c, etat))
    sortie["message_final"] = svc.message_final(session, c)
    sortie["historique"] = svc.historique(session, c)
    sortie.update(_meta(session, c))
    return EntretienSortie(**sortie)


@router.post("/api/entretien/{token}/messages", response_model=TourSortie)
async def envoyer_message(
    token: str,
    corps: MessageEntree,
    background: BackgroundTasks,
    session: Session = Depends(get_session),
    llm: LLMClient = Depends(get_llm_client),
) -> TourSortie:
    """Envoie la réponse du candidat au pré-entretien et renvoie la question suivante."""
    c = _candidat_par_jeton_ou_404(session, token)
    engine = session.get_bind()  # même base que la requête (jamais une base par défaut)
    tour = await svc.traiter_message(
        session, c, corps.message, corps.input_mode, llm,
        background=background, session_factory=lambda: Session(engine),
    )
    return TourSortie(**_sortie(c, tour, avec_tour=True), **_meta(session, c))


@router.post("/api/entretien/{token}/langue", response_model=EntretienSortie)
async def choisir_langue(
    token: str,
    corps: LangueEntree,
    session: Session = Depends(get_session),
    llm: LLMClient = Depends(get_llm_client),
) -> EntretienSortie:
    """Enregistre la langue choisie par le candidat pour le pré-entretien."""
    c = _candidat_par_jeton_ou_404(session, token)
    svc.definir_langue(session, c, corps.langue)
    etat = await svc.assurer_etat(session, c, llm)
    return EntretienSortie(**_sortie(c, svc.decrire_etat(c, etat)), **_meta(session, c))


@router.post("/api/entretien/{token}/consentement-vocal", response_model=EntretienSortie)
async def consentement_vocal(
    token: str,
    corps: ConsentementEntree,
    session: Session = Depends(get_session),
    llm: LLMClient = Depends(get_llm_client),
) -> EntretienSortie:
    """Enregistre le consentement du candidat avant tout enregistrement vocal."""
    c = _candidat_par_jeton_ou_404(session, token)
    svc.enregistrer_consentement_vocal(session, c, corps.consentement)
    etat = await svc.assurer_etat(session, c, llm)
    return EntretienSortie(**_sortie(c, svc.decrire_etat(c, etat)), **_meta(session, c))


# --------------------------------------------------------------------------- audio (tâche 10.4)
# Les routes ci-dessous sont sous /api/entretien/ : limitation de débit de 30 req/min/IP (16.6).
# Aucun octet audio n'est persisté ni journalisé ; l'endpoint audio n'avance jamais la
# Machine_États : la transcription n'est traitée qu'après confirmation via POST …/messages.
CLOSING_PATH_VALUE = "closing"  # valeur de {n} pour l'audio du message de clôture

MSG_TEXTE = {
    "consentement": {
        "fr": "Le consentement vocal est requis avant tout enregistrement. Vous pouvez continuer en mode texte.",
        "en": "Voice consent is required before any recording. You can continue in text mode.",
    },
    "type": {
        "fr": "Format audio non supporté ou fichier invalide. Vous pouvez continuer en mode texte.",
        "en": "Unsupported audio format or invalid file. You can continue in text mode.",
    },
    "taille": {
        "fr": "Enregistrement trop volumineux (5 Mo maximum). Vous pouvez continuer en mode texte.",
        "en": "Recording too large (5 MB maximum). You can continue in text mode.",
    },
    "cle": {
        "fr": "Le mode vocal est indisponible. Poursuivez en mode texte.",
        "en": "Voice mode is unavailable. Please continue in text mode.",
    },
    "stt": {
        "fr": "La transcription est indisponible. Poursuivez en mode texte.",
        "en": "Transcription is unavailable. Please continue in text mode.",
    },
    "tts": {
        "fr": "Synthèse vocale indisponible : lecture en texte seul.",
        "en": "Speech synthesis unavailable: text only.",
    },
    "silence": {
        "fr": "Je n'ai rien entendu. Pouvez-vous répéter ?",
        "en": "I did not hear anything. Could you repeat?",
    },
    "inintelligible": {
        "fr": "Je n'ai pas compris l'enregistrement. Pouvez-vous répéter ?",
        "en": "I could not understand the recording. Could you repeat?",
    },
    "echec_final": {
        "fr": "Je n'arrive toujours pas à vous entendre. Passons au mode texte.",
        "en": "I still cannot hear you. Let's switch to text mode.",
    },
    "langue": {
        "fr": "Nous poursuivons en français ou en anglais : quelle langue préférez-vous ?",
        "en": "We continue in French or English: which language do you prefer?",
    },
}


def _erreur_audio(
    status: int, code: str, cle: str, langue: str, *, propose_mode_texte: bool = True
) -> JSONResponse:
    msgs = MSG_TEXTE[cle]
    return JSONResponse(
        status_code=status,
        content={
            "detail": msgs.get(langue, msgs["fr"]),
            "message_fr": msgs["fr"],
            "message_en": msgs["en"],
            "code": code,
            "propose_mode_texte": propose_mode_texte,
        },
    )


def get_audio_service(llm: LLMClient = Depends(get_llm_client)) -> AudioService:
    return AudioService(llm)


_tts_services: dict[int, tuple[LLMClient, TTSService]] = {}


def get_tts_service(llm: LLMClient = Depends(get_llm_client)) -> TTSService:
    """Un TTSService (donc un cache des questions fixes) par client LLM."""
    entree = _tts_services.get(id(llm))
    if entree is None or entree[0] is not llm:
        entree = (llm, TTSService(llm))
        _tts_services[id(llm)] = entree
    return entree[1]


@router.post("/api/entretien/{token}/audio", response_model=TranscriptionSortie)
async def transcrire_audio(
    token: str,
    audio: UploadFile = File(...),  # champ multipart « audio »
    session: Session = Depends(get_session),
    llm: LLMClient = Depends(get_llm_client),
    audio_svc: AudioService = Depends(get_audio_service),
):
    """Transcrit une réponse vocale (60 secondes maximum). L'audio est supprimé après transcription ; seul le texte est gardé."""
    c = _candidat_par_jeton_ou_404(session, token)
    etat = await svc.assurer_etat(session, c, llm)
    langue = c.langue_entretien or "fr"

    if c.voice_consent is not True:  # 15.8 : avant tout enregistrement
        return _erreur_audio(403, "consentement_vocal_requis", "consentement", langue)
    if not load_settings().llm_available:  # 16.10
        return _erreur_audio(503, "llm_api_key_missing", "cle", langue)
    if etat.clos or me.question_suivante(etat) is None:
        return JSONResponse(
            status_code=409,
            content={"detail": "Entretien terminé.", "code": "entretien_clos",
                     "propose_mode_texte": False},
        )

    blob = await audio.read(MAX_AUDIO_BYTES + 1)  # lecture bornée
    try:
        resultat = await audio_svc.transcrire(
            blob, langue=langue, echecs_precedents=svc.echecs_audio(c)
        )
    except AudioTooLargeError:
        return _erreur_audio(422, "audio_trop_volumineux", "taille", langue)
    except (AudioInvalidError, NormalisationError):
        return _erreur_audio(422, "audio_invalide", "type", langue)
    except (AudioUnavailableError, LLMError):  # inclut clé absente (503)
        return _erreur_audio(503, "audio_unavailable", "stt", langue)
    finally:
        blob = b""  # noqa: F841 - l'audio n'est conservé nulle part
        await audio.close()

    if resultat.status != "ok":
        svc.definir_echecs_audio(session, c, svc.echecs_audio(c) + 1)
        cle = "echec_final" if resultat.propose_mode_texte else resultat.status
        msgs = MSG_TEXTE[cle]
        return TranscriptionSortie(
            transcript="",
            langue_detectee=resultat.langue_detectee,
            statut=resultat.status,
            relancer=resultat.relancer,
            propose_mode_texte=resultat.propose_mode_texte,
            propose_langue=False,
            message=msgs.get(langue, msgs["fr"]),
        )

    if svc.echecs_audio(c):
        svc.definir_echecs_audio(session, c, 0)
    det = (resultat.langue_detectee or "").strip().lower()[:2] or None
    etrangere = det is not None and det not in ("fr", "en")
    msg_langue = MSG_TEXTE["langue"]
    return TranscriptionSortie(
        transcript=resultat.transcript,
        langue_detectee=resultat.langue_detectee,
        statut="ok",
        relancer=False,
        propose_mode_texte=False,
        propose_langue=etrangere,
        message=msg_langue.get(langue, msg_langue["fr"]) if etrangere else None,
    )


@router.get("/api/entretien/{token}/questions/{n}/audio")
async def audio_question(
    token: str,
    n: str,
    session: Session = Depends(get_session),
    llm: LLMClient = Depends(get_llm_client),
    tts: TTSService = Depends(get_tts_service),
):
    """Audio TTS de la question d'index ``n`` (1-based, identique à ``question.index``).

    ``n`` = ``closing`` : message de remerciement de clôture (jamais mis en cache). Le texte
    synthétisé est exactement le texte affiché. Questions fixes : cache par langue.
    """
    c = _candidat_par_jeton_ou_404(session, token)
    etat = await svc.assurer_etat(session, c, llm)
    langue = c.langue_entretien or "fr"

    if n == CLOSING_PATH_VALUE:
        if not (etat.clos or me.question_suivante(etat) is None):
            raise HTTPException(status_code=404, detail="Question introuvable.")
        texte, qid, fixe = svc.TEXTES[langue]["cloture"], "cloture", False
    elif n.isdigit():
        trouve = svc.question_par_index(c, etat, int(n))
        if trouve is None:
            raise HTTPException(status_code=404, detail="Question introuvable.")
        q, texte = trouve
        qid, fixe = q.id, q.type == "fixe"
    else:
        raise HTTPException(status_code=404, detail="Question introuvable.")

    if not load_settings().llm_available:
        return _erreur_audio(503, "llm_api_key_missing", "cle", langue)
    try:
        synthese = await tts.audio_pour_question(qid, texte, langue, fixe=fixe, texte_affiche=texte)
    except (TTSUnavailableError, LLMError):
        return _erreur_audio(503, "tts_unavailable", "tts", langue)
    return Response(
        content=synthese.audio,
        media_type=tts.type_mime(synthese),
        headers={"Cache-Control": "private, max-age=3600" if fixe else "no-store"},
    )
