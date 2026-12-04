"use client";

import type { ReactNode } from "react";
import Icon, { type IconName } from "@/components/ui/Icon";
import { Label } from "@/components/ui/Card";
import { t, type DictKey, type Lang } from "@/lib/i18n";
import ChoiceCard from "./ChoiceCard";

interface Props {
  lang: Lang;
  /** Reprise d'un entretien déjà commencé (10.3). */
  resuming: boolean;
  /** Intitulé du poste, s'il est connu. */
  jobTitle?: string | null;
  busyLangue: boolean;
  onLanguage: (l: Lang) => void;
  onStartText: () => void;
  /** Faux : le choix « écrit » devient l'action principale. */
  voiceAvailable?: boolean;
  /** Emplacement du choix « voix » (VoiceEntry) : affiché avant le choix « écrit ». */
  children?: ReactNode;
}

const LANGUES: { code: Lang; libelle: string }[] = [
  { code: "fr", libelle: "Français" },
  { code: "en", libelle: "English" },
];

const FACTS: { icon: IconName; lead: DictKey; text: DictKey }[] = [
  { icon: "clock", lead: "factDurationLead", text: "infoDuration" },
  { icon: "shield", lead: "factAiLead", text: "infoAi" },
  { icon: "user", lead: "factHumanLead", text: "infoHumanReview" },
  { icon: "refresh", lead: "factResumeLead", text: "infoResume" },
];

/**
 * Accueil : un premier échange, pas un formulaire. Qui demande, combien de temps, ce que fait
 * l'IA, qui décide, puis un choix net entre voix et écrit.
 */
export default function InterviewWelcome({
  lang,
  resuming,
  jobTitle,
  busyLangue,
  onLanguage,
  onStartText,
  voiceAvailable = true,
  children,
}: Props) {
  return (
    <div className="flex flex-col gap-6">
      <header>
        <p className="font-display text-small font-semibold uppercase tracking-[0.14em] text-ink-mute">
          {t(lang, resuming ? "welcomeBackEyebrow" : "welcomeEyebrow")} · {t(lang, "brandName")}
        </p>
        {jobTitle ? (
          <p className="mt-2 text-lead font-semibold text-ink" data-testid="job-title">
            {t(lang, "jobLabel")} {jobTitle}
          </p>
        ) : null}
        <h1 className="mt-2">{t(lang, resuming ? "welcomeBackTitle" : "welcomeTitle")}</h1>
        <p className="mt-3 max-w-prose text-lead text-ink-soft">
          {t(lang, resuming ? "welcomeBackIntro" : "welcomeIntro")}
        </p>
      </header>

      <section aria-labelledby="faits" className="rounded-lg border border-line bg-surface shadow-label">
        <Label as="h2" id="faits" className="border-b-2 border-dashed border-line-strong px-4 py-2.5">
          {t(lang, "factsTitle")}
        </Label>
        <ul className="divide-y divide-line">
          {FACTS.map((f) => (
            <li key={f.lead} className="flex items-start gap-3 px-4 py-3">
              <Icon name={f.icon} size={22} className="mt-0.5 text-ink" />
              <div>
                <p className="font-semibold text-ink">{t(lang, f.lead)}</p>
                <p className="text-small text-ink-soft">{t(lang, f.text)}</p>
              </div>
            </li>
          ))}
        </ul>
      </section>

      <fieldset>
        <legend className="mb-2 text-small font-medium text-ink">{t(lang, "chooseLanguage")}</legend>
        <div className="grid grid-cols-2 gap-2">
          {LANGUES.map((l) => (
            <button
              key={l.code}
              type="button"
              lang={l.code}
              aria-pressed={lang === l.code}
              disabled={busyLangue}
              onClick={() => onLanguage(l.code)}
              className={`flex min-h-touch items-center justify-center gap-2 rounded border-2 px-3 text-body font-medium transition-colors disabled:opacity-60 ${
                lang === l.code
                  ? "border-ink bg-ink text-ink-inverse"
                  : "border-line-strong bg-surface text-ink hover:bg-sunken"
              }`}
            >
              {lang === l.code ? <Icon name="check" size={16} strokeWidth={2.5} /> : null}
              {l.libelle}
            </button>
          ))}
        </div>
      </fieldset>

      <section aria-labelledby="choix" className="flex flex-col gap-3">
        <h2 id="choix" className="!text-h3">
          {t(lang, "chooseMode")}
        </h2>
        {children}
        <ChoiceCard
          id="choix-ecrit"
          primary={!voiceAvailable}
          icon="edit"
          title={t(lang, resuming ? "resumeText" : "startText")}
          hint={t(lang, "startTextHint")}
          busy={busyLangue}
          onClick={onStartText}
        />
      </section>
    </div>
  );
}
