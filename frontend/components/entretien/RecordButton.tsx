"use client";

import Icon, { Spinner } from "@/components/ui/Icon";
import { t, type Lang } from "@/lib/i18n";

export type RecordState = "idle" | "recording" | "transcribing" | "playing";

interface Props {
  lang: Lang;
  state: RecordState;
  elapsed: number;
  maxSeconds: number;
  disabled?: boolean;
  onPress: () => void;
}

const fmt = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

const R = 40;
const CIRC = 2 * Math.PI * R;

/**
 * Bouton d'enregistrement : 68 px (au moins 64 px), entouré d'un anneau qui se remplit sur 60 s.
 * Appui pour démarrer, second appui pour arrêter (14.13). Chaque état a une icône, une couleur
 * et une phrase d'état annoncée aux lecteurs d'écran (la couleur n'est jamais seule).
 */
export default function RecordButton({ lang, state, elapsed, maxSeconds, disabled, onPress }: Props) {
  const recording = state === "recording";
  const busy = state === "transcribing";
  const label = recording ? t(lang, "recStop") : busy ? t(lang, "recStatusTranscribing") : t(lang, "recStart");
  const statusKey =
    state === "recording"
      ? "recStatusRecording"
      : state === "transcribing"
        ? "recStatusTranscribing"
        : state === "playing"
          ? "recStatusPlaying"
          : "recStatusIdle";
  const progress = recording ? Math.min(1, elapsed / maxSeconds) : 0;

  return (
    <div className="flex flex-col items-center gap-1">
      <div className="relative h-[88px] w-[88px]">
        <svg viewBox="0 0 88 88" aria-hidden="true" className="absolute inset-0 -rotate-90">
          <circle cx="44" cy="44" r={R} fill="none" stroke="var(--line)" strokeWidth="5" />
          <circle
            cx="44"
            cy="44"
            r={R}
            fill="none"
            stroke="var(--danger)"
            strokeWidth="5"
            strokeLinecap="round"
            strokeDasharray={CIRC}
            strokeDashoffset={CIRC * (1 - progress)}
            className="transition-[stroke-dashoffset] duration-1000 ease-linear"
          />
        </svg>
        {recording ? (
          <span aria-hidden="true" className="absolute inset-[10px] animate-pulseRing rounded-full border-2 border-danger" />
        ) : null}
        <button
          type="button"
          onClick={onPress}
          disabled={disabled || busy}
          aria-label={label}
          aria-pressed={recording}
          className={`absolute inset-[10px] flex items-center justify-center rounded-full border-2 transition-[transform,background-color] duration-150 active:scale-95 disabled:cursor-not-allowed disabled:opacity-60 ${
            recording
              ? "border-ink bg-danger text-ink-inverse"
              : busy
                ? "border-line-strong bg-sunken text-ink"
                : "border-ink bg-signal text-ink shadow-label hover:bg-signal-deep"
          }`}
        >
          {recording ? (
            <Icon name="stop" size={28} fill="currentColor" />
          ) : busy ? (
            <Spinner size={26} />
          ) : (
            <Icon name="mic" size={30} />
          )}
        </button>
      </div>
      <p role="status" aria-live="polite" className="text-center text-body font-medium text-ink">
        {t(lang, statusKey)}
      </p>
      {recording ? (
        <p role="timer" className="font-mono text-small font-medium text-danger">
          <span className="sr-only">{t(lang, "recTimer")} : </span>
          {fmt(elapsed)} / {fmt(maxSeconds)}
        </p>
      ) : (
        <p className="font-mono text-micro text-ink-mute">{t(lang, "recMax")}</p>
      )}
    </div>
  );
}
