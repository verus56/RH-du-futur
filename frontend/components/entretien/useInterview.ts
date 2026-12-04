"use client";

// État du Pré-entretien côté Candidat (tâche 9.5).
// Le Frontend ne décide rien : il affiche l'état renvoyé par le Backend (Machine_États).
// `submitAnswer` est le point d'envoi unique : la saisie texte l'appelle avec input_mode "text",
// le parcours vocal (tâche 11) l'appellera avec la Transcription confirmée et input_mode "voice".

import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError,
  choisirLangueEntretien,
  envoyerReponseEntretien,
  getEntretien,
} from "@/lib/api";
import type { EtatEntretien, InputMode, LangueEntretien } from "@/lib/types";

export type ChatRole = "agent" | "candidat";

export interface ChatMessage {
  id: string;
  role: ChatRole;
  texte: string;
  /** "question" : texte de la question, affiché comme ligne de sous-titre. */
  kind: "question" | "info" | "reponse";
}

export type Phase = "loading" | "invalid" | "load_error" | "welcome" | "chat" | "closed";

let compteur = 0;
const nouvelId = () => `m${++compteur}`;

function messageQuestion(etat: EtatEntretien): ChatMessage | null {
  if (etat.clos || !etat.question) return null;
  return { id: nouvelId(), role: "agent", texte: etat.question.texte, kind: "question" };
}

export function useInterview(token: string) {
  const [phase, setPhase] = useState<Phase>("loading");
  const [etat, setEtat] = useState<EtatEntretien | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [sending, setSending] = useState(false);
  const [busyLangue, setBusyLangue] = useState(false);
  const [networkError, setNetworkError] = useState(false);
  const envoiEnCours = useRef(false);

  const charger = useCallback(async () => {
    setPhase("loading");
    try {
      const e = await getEntretien(token);
      setEtat(e);
      setPhase(e.clos ? "closed" : "welcome");
    } catch (err) {
      setPhase(err instanceof ApiError && err.status === 404 ? "invalid" : "load_error");
    }
  }, [token]);

  useEffect(() => {
    void charger();
  }, [charger]);

  const choisirLangue = useCallback(
    async (langue: LangueEntretien) => {
      if (!etat || etat.langue === langue) return;
      setBusyLangue(true);
      setNetworkError(false);
      try {
        setEtat(await choisirLangueEntretien(token, langue));
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) setPhase("invalid");
        else setNetworkError(true);
      } finally {
        setBusyLangue(false);
      }
    },
    [etat, token],
  );

  /** Démarre (ou reprend) le chat à la question courante renvoyée par le Backend (10.3). */
  const demarrer = useCallback(() => {
    if (!etat) return;
    const q = messageQuestion(etat);
    // Reprise : on réaffiche les échanges passés (historique) avant la question courante.
    const passe: ChatMessage[] = (etat.historique ?? []).map((h) => ({
      id: nouvelId(),
      role: h.role,
      texte: h.texte,
      kind: h.role === "agent" ? "info" : "reponse",
    }));
    setMessages(q ? [...passe, q] : passe);
    setNetworkError(false);
    setPhase(etat.clos ? "closed" : "chat");
  }, [etat]);

  /**
   * Envoie une réponse au Backend. Renvoie true si elle a été acceptée (le champ peut être vidé),
   * false en cas d'échec réseau (le texte doit être conservé pour réessayer).
   */
  const submitAnswer = useCallback(
    async (message: string, inputMode: InputMode = "text"): Promise<boolean> => {
      const texte = message.trim();
      if (!texte || envoiEnCours.current || !etat || etat.clos) return false;
      envoiEnCours.current = true;
      setSending(true);
      setNetworkError(false);
      try {
        const tour = await envoyerReponseEntretien(token, texte, inputMode);
        setMessages((prev) => {
          const suite: ChatMessage[] = [];
          if (!tour.saisie_vide) {
            suite.push({ id: nouvelId(), role: "candidat", texte, kind: "reponse" });
          }
          if (tour.reponse_agent) {
            suite.push({ id: nouvelId(), role: "agent", texte: tour.reponse_agent, kind: "info" });
          }
          const q = tour.saisie_vide ? null : messageQuestion(tour);
          if (q) suite.push(q);
          return [...prev, ...suite];
        });
        setEtat(tour);
        if (tour.clos) setPhase("closed");
        return true;
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) setPhase("invalid");
        else setNetworkError(true);
        return false;
      } finally {
        envoiEnCours.current = false;
        setSending(false);
      }
    },
    [etat, token],
  );

  return {
    phase,
    etat,
    lang: (etat?.langue ?? "fr") as LangueEntretien,
    messages,
    sending,
    busyLangue,
    networkError,
    recharger: charger,
    choisirLangue,
    demarrer,
    submitAnswer,
  };
}
