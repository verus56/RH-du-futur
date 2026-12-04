import Icon from "@/components/ui/Icon";
import { t, type DictKey, type Lang } from "@/lib/i18n";

const STEPS: DictKey[] = ["stepConsent", "stepMic", "stepTest"];

/** Fil d'étapes du mode vocal : Accord, Micro, Test (3 étapes). `current` = 4 : tout est fait. */
export default function VoiceStepTrail({ lang, current }: { lang: Lang; current: 1 | 2 | 3 | 4 }) {
  return (
    <ol aria-label={t(lang, "stepsLabel")} className="flex items-center gap-2">
      {STEPS.map((key, i) => {
        const n = i + 1;
        const done = n < current;
        const here = n === current;
        return (
          <li key={key} aria-current={here ? "step" : undefined} className="flex flex-1 items-center gap-2 last:flex-none">
            <span
              className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full border-2 border-ink font-mono text-micro font-medium ${
                here ? "bg-signal text-ink" : done ? "bg-ink text-ink-inverse" : "bg-sunken text-ink-soft"
              }`}
            >
              {done ? <Icon name="check" size={14} strokeWidth={2.5} /> : n}
            </span>
            <span className={`text-small ${here ? "font-semibold text-ink" : "text-ink-mute"}`}>
              {t(lang, key)}
            </span>
            {n < 3 ? <span aria-hidden="true" className="h-0 flex-1 border-t-2 border-dashed border-line-strong" /> : null}
          </li>
        );
      })}
    </ol>
  );
}
