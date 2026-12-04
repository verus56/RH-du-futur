"use client";

import Icon from "@/components/ui/Icon";
import { t, type Lang } from "@/lib/i18n";

interface Props {
  lang: Lang;
  mode: "voice" | "text";
  /** Raison pour laquelle la voix est indisponible ; le segment « Voix » est alors inactif. */
  voiceUnavailableReason?: string | null;
  onVoice: () => void;
  onText: () => void;
}

/** Bascule voix / écrit, toujours visible dans la zone du pouce. Chaque segment fait 44 px de haut. */
export default function ModeSwitch({ lang, mode, voiceUnavailableReason, onVoice, onText }: Props) {
  const seg = (active: boolean, off = false) =>
    `flex min-h-touch flex-1 items-center justify-center gap-2 rounded-sm text-small font-semibold transition-colors ${
      active
        ? "bg-ink text-ink-inverse"
        : off
          ? "cursor-not-allowed text-ink-mute"
          : "text-ink hover:bg-sunken"
    }`;
  return (
    <div>
      <div
        role="group"
        aria-label={t(lang, "modeGroup")}
        className="flex gap-1 rounded border-2 border-ink bg-surface p-0.5"
      >
        <button
          type="button"
          aria-pressed={mode === "voice"}
          aria-disabled={voiceUnavailableReason ? true : undefined}
          aria-describedby={voiceUnavailableReason ? "mode-voix-raison" : undefined}
          onClick={() => {
            if (!voiceUnavailableReason && mode !== "voice") onVoice();
          }}
          className={seg(mode === "voice", !!voiceUnavailableReason)}
        >
          <Icon name="mic" size={18} />
          {t(lang, "modeVoiceShort")}
        </button>
        <button
          type="button"
          aria-pressed={mode === "text"}
          onClick={() => {
            if (mode !== "text") onText();
          }}
          className={seg(mode === "text")}
        >
          <Icon name="edit" size={18} />
          {t(lang, "modeTextShort")}
        </button>
      </div>
      {voiceUnavailableReason ? (
        <p id="mode-voix-raison" className="mt-1 text-micro tracking-normal text-ink-mute">
          {voiceUnavailableReason}
        </p>
      ) : null}
    </div>
  );
}
