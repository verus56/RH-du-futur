"use client";

// Saisie vocale (tâche 11.2) : enregistrement -> POST /audio -> onTranscript.
// La confirmation/modification de la transcription relève de la tâche 11.3.

import { useCallback, useEffect, useRef, useState } from "react";
import { AudioError, postAudioEntretien, type AudioEntretienResultat } from "@/lib/api";
import { t, type DictKey, type Lang } from "@/lib/i18n";
import { Button } from "@/components/ui/Button";
import { Callout } from "@/components/ui/Callout";
import RecordButton, { type RecordState } from "./RecordButton";
import { useRecorder, type RecorderError } from "./useRecorder";

export type VoiceFallbackTextReason = "silence" | "error" | "mic";

export interface TranscriptMeta {
  langue_detectee: string | null;
  propose_langue: string | null;
}

interface Props {
  token: string;
  lang: Lang;
  /** Question en cours de lecture (TTS) : affiche l'état « lecture ». */
  playing?: boolean;
  /** Arrête la lecture TTS en cours ; appelé avant de démarrer un enregistrement (14.14). */
  stopPlayback?: () => void;
  /** Désactivé pendant l'envoi de la réponse ou quand l'entretien est clos. */
  disabled?: boolean;
  onTranscript: (text: string, meta: TranscriptMeta) => void;
  /** Le candidat est invité à passer au texte ; la question en cours est conservée par l'appelant. */
  onFallbackToText: (reason: VoiceFallbackTextReason) => void;
}

export default function VoiceInput({
  token,
  lang,
  playing = false,
  stopPlayback,
  disabled,
  onTranscript,
  onFallbackToText,
}: Props) {
  const [transcribing, setTranscribing] = useState(false);
  const [notice, setNotice] = useState<DictKey | null>(null);
  const [suggestText, setSuggestText] = useState(false);
  const aliveRef = useRef(true);
  useEffect(() => {
    aliveRef.current = true;
    return () => {
      aliveRef.current = false;
    };
  }, []);

  const handleResult = useCallback(
    (r: AudioEntretienResultat) => {
      if (r.transcript.trim() && !r.relancer && !r.propose_mode_texte) {
        setNotice(null);
        setSuggestText(false);
        onTranscript(r.transcript.trim(), {
          langue_detectee: r.langue_detectee,
          propose_langue: r.propose_langue,
        });
        return;
      }
      if (r.propose_mode_texte) {
        setNotice("recSuggestText");
        setSuggestText(true);
      } else {
        setNotice("recRepeat"); // première relance : on reste en mode vocal
      }
    },
    [onTranscript],
  );

  const onComplete = useCallback(
    async (blob: Blob) => {
      setTranscribing(true);
      try {
        const r = await postAudioEntretien(token, blob);
        if (aliveRef.current) handleResult(r);
      } catch (err) {
        if (!aliveRef.current) return;
        // Toute erreur (réseau, délai 20 s, 403/409/422/503) propose le texte (propose_mode_texte).
        if (!(err instanceof AudioError)) console.warn("audio", err);
        setNotice("recErrorText");
        setSuggestText(true);
      } finally {
        if (aliveRef.current) setTranscribing(false);
      }
    },
    [handleResult, token],
  );

  const onError = useCallback(
    (e: RecorderError) => {
      if (e === "empty") {
        setNotice("recRepeat");
        return;
      }
      setNotice("recErrorText");
      setSuggestText(true);
      if (e === "denied" || e === "no_device") onFallbackToText("mic");
    },
    [onFallbackToText],
  );

  const rec = useRecorder({ onComplete: (b) => void onComplete(b), onError });

  const press = () => {
    if (rec.recording) {
      rec.stop();
      return;
    }
    setNotice(null);
    stopPlayback?.(); // la lecture TTS est coupée avant d'enregistrer
    void rec.start();
  };

  const state: RecordState = rec.recording
    ? "recording"
    : transcribing
      ? "transcribing"
      : playing
        ? "playing"
        : "idle";

  return (
    <div className="flex flex-col items-center gap-3">
      <div role="status" aria-live="polite" className="w-full empty:hidden">
        {notice ? <Callout tone="warn">{t(lang, notice)}</Callout> : null}
      </div>
      <RecordButton
        lang={lang}
        state={state}
        elapsed={rec.elapsed}
        maxSeconds={rec.maxSeconds}
        disabled={disabled}
        onPress={press}
      />
      {suggestText ? (
        <Button
          icon="edit"
          full
          onClick={() => onFallbackToText(notice === "recSuggestText" ? "silence" : "error")}
        >
          {t(lang, "recSwitchText")}
        </Button>
      ) : null}
    </div>
  );
}