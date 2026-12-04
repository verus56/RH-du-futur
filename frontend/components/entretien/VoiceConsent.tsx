"use client";

import { Button } from "@/components/ui/Button";
import { Callout } from "@/components/ui/Callout";
import Icon, { type IconName } from "@/components/ui/Icon";
import { t, type DictKey, type Lang } from "@/lib/i18n";
import VoiceStepTrail from "./VoiceStepTrail";

interface Props {
  lang: Lang;
  busy: boolean;
  error: boolean;
  onAccept: () => void;
  onDecline: () => void;
}

const POINTS: { icon: IconName; key: DictKey }[] = [
  { icon: "mic", key: "voiceConsentAi" },
  { icon: "shield", key: "voiceConsentKeep" },
  { icon: "edit", key: "voiceConsentText" },
];

/** Écran de consentement affiché avant toute demande d'accès au micro (15.8). */
export default function VoiceConsent({ lang, busy, error, onAccept, onDecline }: Props) {
  return (
    <section aria-labelledby="voice-consent-title" className="flex flex-col gap-5">
      <VoiceStepTrail lang={lang} current={1} />
      <div>
        <h1 id="voice-consent-title">{t(lang, "voiceConsentTitle")}</h1>
        <p className="mt-2 text-lead text-ink-soft">{t(lang, "voiceConsentIntro")}</p>
      </div>
      <ul className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4 shadow-label">
        {POINTS.map((p) => (
          <li key={p.key} className="flex items-start gap-3">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded border-2 border-ink bg-signal text-ink">
              <Icon name={p.icon} size={20} />
            </span>
            <p className="pt-2 text-body text-ink">{t(lang, p.key)}</p>
          </li>
        ))}
      </ul>
      <div role="status" aria-live="polite" className="empty:hidden">
        {busy ? <p className="text-small text-ink-soft">{t(lang, "voiceConsentSaving")}</p> : null}
        {error ? <Callout tone="danger">{t(lang, "voiceConsentError")}</Callout> : null}
      </div>
      <div className="flex flex-col gap-2">
        <Button variant="primary" icon="mic" full loading={busy} onClick={onAccept} className="min-h-[3.25rem]">
          {t(lang, "voiceConsentAccept")}
        </Button>
        <Button full disabled={busy} onClick={onDecline}>
          {t(lang, "voiceConsentDecline")}
        </Button>
      </div>
    </section>
  );
}
