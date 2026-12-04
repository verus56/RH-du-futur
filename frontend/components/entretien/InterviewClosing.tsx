"use client";

import { t, type DictKey, type Lang } from "@/lib/i18n";
import Icon, { type IconName } from "@/components/ui/Icon";
import { Label } from "@/components/ui/Card";
import Waveform from "./Waveform";

interface Props {
  lang: Lang;
  /** Message final (invitation ou refus) validé par le Recruteur ; affiché en texte uniquement (12.2, 12.8). */
  messageFinal?: string | null;
  /** Texte de remerciement exact fourni par le Backend (identique à celui lu en voix). */
  messageCloture?: string | null;
  /** Synthèse vocale de la clôture en cours de chargement/lecture. */
  speaking?: boolean;
}

const NEXT: { icon: IconName; lead: DictKey; text: DictKey }[] = [
  { icon: "user", lead: "next1Lead", text: "next1Text" },
  { icon: "clock", lead: "next2Lead", text: "next2Text" },
  { icon: "shield", lead: "next3Lead", text: "next3Text" },
];

/** Remerciement de fin d'entretien avec le délai de réponse (12.1), puis message final s'il existe. */
export default function InterviewClosing({ lang, messageFinal, messageCloture, speaking }: Props) {
  return (
    <section className="flex flex-col gap-5" aria-labelledby="closing-title">
      <header>
        <p className="inline-flex -rotate-1 items-center gap-1.5 rounded-sm border-2 border-ok px-2 py-0.5 font-display text-small font-semibold uppercase tracking-[0.12em] text-ok">
          <Icon name="check" size={16} />
          {t(lang, "closingStamp")}
        </p>
        <h1 id="closing-title" className="mt-3">
          {t(lang, "closingTitle")}
        </h1>
      </header>

      <div
        aria-live="polite"
        data-subtitle=""
        data-speaking={speaking ? "true" : undefined}
        className="relative overflow-hidden rounded-lg border-2 border-ink bg-surface py-4 pl-6 pr-4 shadow-lift"
      >
        <div className={`absolute inset-y-0 left-0 w-2.5 ${speaking ? "hazard" : "bg-ok"}`} aria-hidden="true" />
        {speaking ? (
          <div className="mb-2 flex items-center gap-2 text-small font-medium text-ink-soft">
            <Waveform active />
            <span aria-hidden="true">{t(lang, "speakerPlaying")}</span>
          </div>
        ) : null}
        {messageCloture ? (
          <p className="whitespace-pre-wrap break-words text-lead text-ink">{messageCloture}</p>
        ) : (
          <>
            <p className="text-lead font-medium text-ink">{t(lang, "thanks")}</p>
            <p className="mt-1 text-body text-ink-soft">{t(lang, "thanksReview")}</p>
            <p className="mt-1 text-body text-ink-soft">{t(lang, "thanksDelay")}</p>
          </>
        )}
      </div>

      {messageFinal ? (
        <article className="rounded-lg border-2 border-ink bg-surface shadow-label">
          <div className="border-b-2 border-dashed border-line-strong px-4 py-2.5">
            <h2 className="text-h3">{t(lang, "finalMessageTitle")}</h2>
            <p className="text-small text-ink-mute">{t(lang, "finalMessageNote")}</p>
          </div>
          {/* Texte brut uniquement : jamais de HTML ni de lecture vocale (12.8). */}
          <p className="whitespace-pre-wrap break-words px-4 py-4 text-body text-ink">{messageFinal}</p>
        </article>
      ) : null}

      <div>
        <Label as="h2" className="mb-2">
          {t(lang, "whatNext")}
        </Label>
        <ol className="flex flex-col">
          {NEXT.map((n, i) => (
            <li key={n.lead} className="flex gap-3">
              <div className="flex flex-col items-center" aria-hidden="true">
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border-2 border-ink bg-signal text-ink">
                  <Icon name={n.icon} size={18} />
                </span>
                {i < NEXT.length - 1 ? <span className="my-1 w-0 flex-1 border-l-2 border-dashed border-line-strong" /> : null}
              </div>
              <div className={i < NEXT.length - 1 ? "pb-4" : ""}>
                <p className="pt-1.5 font-semibold text-ink">
                  {t(lang, n.lead)}
                </p>
                <p className="text-small text-ink-soft">{t(lang, n.text)}</p>
              </div>
            </li>
          ))}
        </ol>
      </div>

      <p className="border-t-2 border-dashed border-line-strong pt-3 text-small text-ink-mute">
        {t(lang, "closeHint")}
      </p>
    </section>
  );
}
