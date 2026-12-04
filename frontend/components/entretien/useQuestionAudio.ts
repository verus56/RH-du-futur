"use client";

// Lecture TTS des questions et du message de clôture (tâche 11.3 ; 11.12, 11.16, 14.17).
// Un seul HTMLAudioElement. Délai de 20 s pour récupérer l'audio ; tout échec laisse le texte
// affiché (sous-titre) et le parcours continue, avec un avis discret (`failed`).
// Le texte synthétisé par le Backend est exactement `question.texte` (ou `message_cloture`).

import { useCallback, useEffect, useRef, useState } from "react";
import { AUDIO_TIMEOUT_MS, getQuestionAudio } from "@/lib/api";

// WAV silencieux minimal, joué pendant le geste utilisateur pour autoriser les lectures suivantes (iOS/Safari).
const SILENCE =
  "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQAAAAA=";

export function useQuestionAudio(token: string) {
  const [playing, setPlaying] = useState(false);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  const elRef = useRef<HTMLAudioElement | null>(null);
  const urlRef = useRef<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const seqRef = useRef(0);

  const element = useCallback(() => {
    if (!elRef.current) elRef.current = new Audio();
    return elRef.current;
  }, []);

  const release = useCallback(() => {
    if (urlRef.current) {
      URL.revokeObjectURL(urlRef.current);
      urlRef.current = null;
    }
  }, []);

  /** Coupe la lecture et toute récupération en cours. */
  const stop = useCallback(() => {
    seqRef.current++;
    abortRef.current?.abort();
    abortRef.current = null;
    const el = elRef.current;
    if (el) {
      el.pause();
      el.removeAttribute("src");
      el.load();
    }
    release();
    setPlaying(false);
    setLoading(false);
  }, [release]);

  /** À appeler de façon synchrone dans un geste utilisateur (bouton) avant la première lecture. */
  const unlock = useCallback(() => {
    const el = element();
    el.src = SILENCE;
    void el.play().catch(() => undefined);
  }, [element]);

  const play = useCallback(
    async (n: number | "closing") => {
      stop();
      const seq = seqRef.current;
      setFailed(false);
      setLoading(true);
      const controller = new AbortController();
      abortRef.current = controller;
      const timer = setTimeout(() => controller.abort(), AUDIO_TIMEOUT_MS);
      try {
        const blob = await getQuestionAudio(token, n, controller.signal);
        if (seq !== seqRef.current) return;
        const el = element();
        release();
        const url = URL.createObjectURL(blob);
        urlRef.current = url;
        el.onended = () => {
          if (seq === seqRef.current) setPlaying(false);
        };
        el.onerror = () => {
          if (seq !== seqRef.current) return;
          setPlaying(false);
          setFailed(true);
        };
        el.src = url;
        setLoading(false);
        setPlaying(true);
        await el.play();
      } catch {
        if (seq !== seqRef.current) return;
        setPlaying(false);
        setLoading(false);
        setFailed(true);
      } finally {
        clearTimeout(timer);
      }
    },
    [element, release, stop, token],
  );

  useEffect(
    () => () => {
      seqRef.current++;
      abortRef.current?.abort();
      elRef.current?.pause();
      if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    },
    [],
  );

  return { playing, loading, failed, play, stop, unlock };
}
