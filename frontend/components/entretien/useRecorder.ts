"use client";

// Enregistrement du micro avec MediaRecorder natif (tâche 11.2 ; 14.13, 14.14).
// Arrêt automatique à 60 s ; les pistes du micro sont toujours arrêtées.

import { useCallback, useEffect, useRef, useState } from "react";
import { stopStream } from "./useVoiceMode";

export const MAX_RECORD_SECONDS = 60;

const MIME_CANDIDATES = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"];

export function pickMimeType(): string | undefined {
  if (typeof MediaRecorder === "undefined") return undefined;
  return MIME_CANDIDATES.find((m) => MediaRecorder.isTypeSupported(m));
}

export type RecorderError = "denied" | "no_device" | "failed" | "empty";

interface Options {
  /** Appelé avec l'enregistrement terminé (arrêt manuel ou automatique). */
  onComplete: (blob: Blob) => void;
  onError: (error: RecorderError) => void;
  maxSeconds?: number;
}

export function useRecorder({ onComplete, onError, maxSeconds = MAX_RECORD_SECONDS }: Options) {
  const [recording, setRecording] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const cancelledRef = useRef(false);
  const cbRef = useRef({ onComplete, onError });
  cbRef.current = { onComplete, onError };

  const clearTimer = useCallback(() => {
    if (timerRef.current) clearInterval(timerRef.current);
    timerRef.current = null;
  }, []);

  const release = useCallback(() => {
    clearTimer();
    stopStream(streamRef.current);
    streamRef.current = null;
    recorderRef.current = null;
    setRecording(false);
  }, [clearTimer]);

  const stop = useCallback(() => {
    const rec = recorderRef.current;
    if (rec && rec.state !== "inactive") rec.stop();
  }, []);

  const start = useCallback(async () => {
    if (recorderRef.current) return;
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (err) {
      const name = err instanceof DOMException ? err.name : "";
      const missing = ["NotFoundError", "OverconstrainedError", "NotReadableError"].includes(name);
      cbRef.current.onError(missing ? "no_device" : "denied");
      return;
    }
    streamRef.current = stream;
    cancelledRef.current = false;
    chunksRef.current = [];
    let rec: MediaRecorder;
    try {
      const mimeType = pickMimeType();
      rec = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
    } catch {
      release();
      cbRef.current.onError("failed");
      return;
    }
    recorderRef.current = rec;
    rec.ondataavailable = (e) => {
      if (e.data && e.data.size > 0) chunksRef.current.push(e.data);
    };
    rec.onerror = () => {
      cancelledRef.current = true;
      release();
      cbRef.current.onError("failed");
    };
    rec.onstop = () => {
      const type = rec.mimeType || chunksRef.current[0]?.type || "audio/webm";
      const blob = new Blob(chunksRef.current, { type });
      chunksRef.current = [];
      const annule = cancelledRef.current;
      release();
      if (annule) return;
      if (blob.size === 0) cbRef.current.onError("empty");
      else cbRef.current.onComplete(blob);
    };
    setElapsed(0);
    const t0 = Date.now();
    timerRef.current = setInterval(() => {
      const s = Math.floor((Date.now() - t0) / 1000);
      setElapsed(Math.min(s, maxSeconds));
      if (s >= maxSeconds) stop(); // arrêt et envoi automatiques à 60 s
    }, 250);
    rec.start();
    setRecording(true);
  }, [maxSeconds, release, stop]);

  /** Abandonne l'enregistrement en cours sans l'envoyer. */
  const cancel = useCallback(() => {
    cancelledRef.current = true;
    const rec = recorderRef.current;
    if (rec && rec.state !== "inactive") rec.stop();
    else release();
  }, [release]);

  // Démontage : libère toujours le micro.
  useEffect(
    () => () => {
      cancelledRef.current = true;
      const rec = recorderRef.current;
      if (rec && rec.state !== "inactive") rec.stop();
      clearTimer();
      stopStream(streamRef.current);
    },
    [clearTimer],
  );

  return { recording, elapsed, maxSeconds, start, stop, cancel };
}
