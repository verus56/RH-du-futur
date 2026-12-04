import type {
  MessageSortie,
  EtatEntretien,
  InputMode,
  LangueEntretien,
  TourEntretien,
  Candidat,
  CandidatDetail,
  Colonne,
  TransitionKanban,
  TypeDecisionFinale,
  CritereBrouillon,
  HealthStatus,
  ListeCandidats,
  UploadResultat,
  OffreDetail,
  OffreResume,
  TexteExtrait,
  VerdictCode,
} from "./types";

// URL du Backend, lue depuis NEXT_PUBLIC_API_URL (même nom en local et en production).
export const API_URL: string =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export async function apiFetch(path: string, init?: RequestInit): Promise<Response> {
  return fetch(`${API_URL}${path}`, init);
}

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
    /** Code machine d'un 409 du Kanban (transition_interdite, confirmation_requise), sinon undefined. */
    public readonly code?: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** Appel JSON typé : lève ApiError si le statut n'est pas 2xx. */
export async function apiJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await apiFetch(path, init);
  if (!res.ok) {
    let detail = `Erreur ${res.status}`;
    let code: string | undefined;
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") detail = body.detail;
      else if (body?.detail && typeof body.detail === "object") {
        if (typeof body.detail.message === "string") detail = body.detail.message;
        if (typeof body.detail.code === "string") code = body.detail.code;
      }
    } catch {
      /* corps non JSON */
    }
    throw new ApiError(res.status, detail, code);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

function jsonInit(method: string, body: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

export const getHealth = () => apiJson<HealthStatus>("/api/health");

export const creerOffre = (texte_annonce: string) =>
  apiJson<OffreDetail>("/api/offres", jsonInit("POST", { texte_annonce }));
/** Convertit une annonce PDF ou DOCX en texte (aucune offre créée : le texte se relit puis s'analyse). */
export const extraireTexteOffre = (fichier: File) => {
  const form = new FormData();
  form.append("fichier", fichier);
  return apiJson<TexteExtrait>("/api/offres/extraction-texte", { method: "POST", body: form });
};

export const listerOffres = () => apiJson<OffreResume[]>("/api/offres");

/** Renomme une offre : seuls les champs fournis sont modifiés (référence vide = effacée). */
export const renommerOffre = (offreId: string, champs: { titre?: string; reference?: string | null }) =>
  apiJson<OffreDetail>(`/api/offres/${offreId}`, jsonInit("PUT", champs));

export const enregistrerCriteres = (offreId: string, criteres: CritereBrouillon[]) =>
  apiJson<OffreDetail>(`/api/offres/${offreId}/criteres`, jsonInit("PUT", { criteres }));

export const getOffre = (offreId: string) =>
  apiJson<OffreDetail>(`/api/offres/${offreId}`);
export const listerCandidats = (offreId: string, verdict?: VerdictCode) =>
  apiJson<ListeCandidats>(
    `/api/offres/${offreId}/candidats${verdict ? `?verdict=${verdict}` : ""}`,
  );

export const deposerCvs = (offreId: string, fichiers: File[]) => {
  const form = new FormData();
  fichiers.forEach((f) => form.append("fichiers", f));
  return apiJson<UploadResultat>(`/api/offres/${offreId}/candidats`, {
    method: "POST",
    body: form,
  });
};

export const getCandidat = (candidatId: string) =>
  apiJson<Candidat>(`/api/candidats/${candidatId}`);

export const supprimerCandidat = (candidatId: string) =>
  apiJson<void>(`/api/candidats/${candidatId}`, { method: "DELETE" });

export const modifierMessage = (candidatId: string, messageId: string, contenu: string) =>
  apiJson<MessageSortie>(
    `/api/candidats/${candidatId}/messages/${messageId}`,
    jsonInit("PUT", { contenu }),
  );

export const envoyerMessage = (candidatId: string, messageId: string) =>
  apiJson<MessageSortie>(
    `/api/candidats/${candidatId}/messages/${messageId}/envoyer`,
    { method: "POST" },
  );

export const getCandidatDetail = (candidatId: string) =>
  apiJson<CandidatDetail>(`/api/candidats/${candidatId}`);

// --- Tableau Kanban (tâche 23.1) ---
/** Liste filtrable par colonne / sous-groupe ; renvoie aussi les compteurs Kanban. */
export const listerCandidatsKanban = (
  offreId: string,
  filtres: { colonne?: Colonne; sous_groupe?: string } = {},
) => {
  const params = new URLSearchParams();
  if (filtres.colonne) params.set("colonne", filtres.colonne);
  if (filtres.sous_groupe) params.set("sous_groupe", filtres.sous_groupe);
  const qs = params.toString();
  return apiJson<ListeCandidats>(`/api/offres/${offreId}/candidats${qs ? `?${qs}` : ""}`);
};

export const selectionnerPourEntretien = (candidatId: string) =>
  apiJson<TransitionKanban>(`/api/candidats/${candidatId}/selection-entretien`, { method: "POST" });

/** Sans `confirmer`, le backend répond 409 confirmation_requise si l'entretien est commencé. */
export const retirerDeSelection = (candidatId: string, confirmer = false) =>
  apiJson<TransitionKanban>(
    `/api/candidats/${candidatId}/retirer${confirmer ? "?confirmer=true" : ""}`,
    { method: "POST" },
  );

/** Crée le brouillon du message final ; la décision n'est enregistrée qu'à l'envoi confirmé. */
export const creerDecisionFinale = (candidatId: string, type: TypeDecisionFinale) =>
  apiJson<TransitionKanban>(`/api/candidats/${candidatId}/decision-finale`, jsonInit("POST", { type }));

export const annulerDecision = (candidatId: string) =>
  apiJson<TransitionKanban>(`/api/candidats/${candidatId}/annulation`, { method: "POST" });

/** Relance l'évaluation (202) ; 409 si l'entretien n'est pas clôturé. */
export const relancerEvaluation = (candidatId: string) =>
  apiJson<unknown>(`/api/candidats/${candidatId}/evaluation/relancer`, { method: "POST" });

// --- Pré-entretien candidat (tâche 9.5) ---
const entretienPath = (token: string, suffixe = "") =>
  `/api/entretien/${encodeURIComponent(token)}${suffixe}`;

export const getEntretien = (token: string) =>
  apiJson<EtatEntretien>(entretienPath(token));

export const choisirLangueEntretien = (token: string, langue: LangueEntretien) =>
  apiJson<EtatEntretien>(entretienPath(token, "/langue"), jsonInit("POST", { langue }));

/** Point d'entrée unique d'envoi d'une réponse (texte saisi ou, plus tard, transcription vocale). */
export const envoyerReponseEntretien = (
  token: string,
  message: string,
  input_mode: InputMode = "text",
) =>
  apiJson<TourEntretien>(
    entretienPath(token, "/messages"),
    jsonInit("POST", { message, input_mode }),
  );

export const enregistrerConsentementVocal = (token: string, consentement: boolean) =>
  apiJson<EtatEntretien>(
    entretienPath(token, "/consentement-vocal"),
    jsonInit("POST", { consentement }),
  );

// --- Saisie vocale (tâche 11.2) ---
export interface AudioEntretienResultat {
  transcript: string;
  langue_detectee: string | null;
  statut: string;
  relancer: boolean;
  propose_mode_texte: boolean;
  propose_langue: string | null;
  message: string | null;
}

export type AudioErreurKind = "no_consent" | "closed" | "invalid" | "unavailable" | "timeout" | "network";

/** Erreur d'envoi audio : le Frontend propose toujours le mode texte (propose_mode_texte). */
export class AudioError extends Error {
  readonly propose_mode_texte = true;
  constructor(
    public readonly kind: AudioErreurKind,
    public readonly status: number | null,
    message: string,
  ) {
    super(message);
    this.name = "AudioError";
  }
}

export const AUDIO_TIMEOUT_MS = 20_000;

const AUDIO_STATUS_KIND: Record<number, AudioErreurKind> = {
  403: "no_consent",
  409: "closed",
  422: "invalid",
  503: "unavailable",
};

/** Envoie l'enregistrement (champ multipart `audio`) ; délai client de 20 s. */
export async function postAudioEntretien(token: string, blob: Blob): Promise<AudioEntretienResultat> {
  const form = new FormData();
  const ext = blob.type.includes("mp4") ? "m4a" : "webm";
  form.append("audio", blob, `reponse.${ext}`);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), AUDIO_TIMEOUT_MS);
  try {
    const res = await apiFetch(entretienPath(token, "/audio"), {
      method: "POST",
      body: form,
      signal: controller.signal,
    });
    if (!res.ok) {
      let detail = `Erreur ${res.status}`;
      try {
        const body = await res.json();
        if (typeof body?.detail === "string") detail = body.detail;
        else if (typeof body?.message === "string") detail = body.message;
      } catch {
        /* corps non JSON */
      }
      throw new AudioError(AUDIO_STATUS_KIND[res.status] ?? "unavailable", res.status, detail);
    }
    return (await res.json()) as AudioEntretienResultat;
  } catch (err) {
    if (err instanceof AudioError) throw err;
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new AudioError("timeout", null, "timeout");
    }
    throw new AudioError("network", null, "network");
  } finally {
    clearTimeout(timer);
  }
}

// --- Lecture vocale des questions (tâche 11.3) ---
/**
 * Audio TTS d'une question (`n` = index 1-based) ou du message de clôture (`"closing"`).
 * Renvoie le Blob audio/mpeg ; lève une erreur sur tout échec (le texte reste affiché).
 */
export async function getQuestionAudio(
  token: string,
  n: number | "closing",
  signal?: AbortSignal,
): Promise<Blob> {
  const res = await apiFetch(entretienPath(token, `/questions/${n}/audio`), { signal });
  if (!res.ok) throw new Error(`audio ${res.status}`);
  return res.blob();
}
