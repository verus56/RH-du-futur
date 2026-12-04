"use client";

// Parcours d'entrée du mode vocal (tâche 11.1) :
// idle -> consent -> permission -> test -> ready | fallback_text.
// Le consentement est enregistré côté Backend avant toute demande d'accès au micro (15.8).
// Tout échec (refus, micro absent, MediaRecorder indisponible, clé API absente) bascule en mode texte.

import { useCallback, useEffect, useRef, useState } from "react";
import { enregistrerConsentementVocal } from "@/lib/api";

export type VoiceStep = "idle" | "consent" | "permission" | "test" | "ready" | "fallback_text";

export type VoiceFallbackReason =
  | "denied"
  | "no_device"
  | "unsupported"
  | "backend_disabled"
  | "declined_consent";

/** Le navigateur peut-il capter et enregistrer le micro ? (10.10) */
export function voiceSupported(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.MediaRecorder !== "undefined" &&
    !!navigator.mediaDevices?.getUserMedia
  );
}

export function stopStream(stream: MediaStream | null) {
  stream?.getTracks().forEach((track) => track.stop());
}

interface Options {
  token: string;
  /** `mode_vocal_disponible` renvoyé par le Backend (16.10). */
  backendAvailable: boolean;
  /** Consentement déjà enregistré (reprise) : l'écran de consentement est sauté si true. */
  alreadyConsented: boolean;
}

export function useVoiceMode({ token, backendAvailable, alreadyConsented }: Options) {
  const [step, setStep] = useState<VoiceStep>("idle");
  const [reason, setReason] = useState<VoiceFallbackReason | null>(null);
  const [stream, setStream] = useState<MediaStream | null>(null);
  const [busy, setBusy] = useState(false);
  const [consentError, setConsentError] = useState(false);
  const streamRef = useRef<MediaStream | null>(null);
  const readyOnce = useRef(false);
  const consentedNow = useRef(false);

  const releaseStream = useCallback(() => {
    stopStream(streamRef.current);
    streamRef.current = null;
    setStream(null);
  }, []);

  useEffect(() => () => stopStream(streamRef.current), []);

  const fallback = useCallback(
    (r: VoiceFallbackReason) => {
      releaseStream();
      setReason(r);
      setStep("fallback_text");
    },
    [releaseStream],
  );

  const requestMic = useCallback(async () => {
    setStep("permission");
    releaseStream();
    try {
      const s = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = s;
      setStream(s);
      setStep("test");
    } catch (err) {
      const name = err instanceof DOMException ? err.name : "";
      if (name === "NotFoundError" || name === "OverconstrainedError" || name === "NotReadableError") {
        fallback("no_device");
      } else {
        fallback("denied");
      }
    }
  }, [fallback, releaseStream]);

  /** Point d'entrée : « Répondre à voix haute ». */
  const start = useCallback(() => {
    setConsentError(false);
    if (!backendAvailable) return fallback("backend_disabled");
    if (!voiceSupported()) return fallback("unsupported");
    if (alreadyConsented || consentedNow.current) void requestMic();
    else setStep("consent");
  }, [alreadyConsented, backendAvailable, fallback, requestMic]);

  const accept = useCallback(async () => {
    setBusy(true);
    setConsentError(false);
    try {
      await enregistrerConsentementVocal(token, true);
    } catch {
      setConsentError(true);
      setBusy(false);
      return;
    }
    consentedNow.current = true;
    setBusy(false);
    await requestMic();
  }, [requestMic, token]);

  const decline = useCallback(async () => {
    setBusy(true);
    try {
      await enregistrerConsentementVocal(token, false);
    } catch {
      /* le texte reste utilisable même si le refus n'a pas pu être enregistré */
    }
    setBusy(false);
    fallback("declined_consent");
  }, [fallback, token]);

  /** Le candidat confirme « je vous entends » : on libère le micro avant la première question. */
  const confirmTest = useCallback(() => {
    releaseStream();
    readyOnce.current = true;
    setStep("ready");
  }, [releaseStream]);

  const chooseText = useCallback(() => fallback("declined_consent"), [fallback]);

  /** Bascule volontaire vers le texte en cours d'entretien (sans message de refus). */
  const switchToText = useCallback(() => {
    releaseStream();
    setReason(null);
    setStep("fallback_text");
  }, [releaseStream]);

  /** Retour au vocal : direct si le micro a déjà été validé, sinon parcours complet (consentement, test). */
  const switchToVoice = useCallback(() => {
    setReason(null);
    if (readyOnce.current) setStep("ready");
    else start();
  }, [start]);

  const cancel = useCallback(() => {
    releaseStream();
    setReason(null);
    setStep("idle");
  }, [releaseStream]);

  return {
    step,
    reason,
    stream,
    busy,
    consentError,
    start,
    accept,
    decline,
    confirmTest,
    retryMic: requestMic,
    chooseText,
    switchToText,
    switchToVoice,
    cancel,
  };
}

export type VoiceMode = ReturnType<typeof useVoiceMode>;
