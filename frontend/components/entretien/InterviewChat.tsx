"use client";

import { useEffect, useRef, type ReactNode } from "react";
import { t, type Lang } from "@/lib/i18n";
import { Button } from "@/components/ui/Button";
import Icon from "@/components/ui/Icon";
import { Label } from "@/components/ui/Card";
import QuestionProgress from "./QuestionProgress";
import Waveform from "./Waveform";
import type { ChatMessage } from "./useInterview";

export interface QuestionVoiceState {
  /** Mode vocal actif : affiche l'indicateur de parole et le bouton « Réécouter ». */
  active: boolean;
  loading: boolean;
  playing: boolean;
  onReplay: () => void;
}

interface Props {
  lang: Lang;
  messages: ChatMessage[];
  /** Index (1-based) de la question courante. */
  questionIndex?: number | null;
  /** Nombre total de questions connu du backend (sinon fourchette « 6 à 9 »). */
  totalQuestions?: number | null;
  /** Entretien clos : tout l'échange passe dans l'historique replié. */
  closed?: boolean;
  voice?: QuestionVoiceState;
  /** Contenu ajouté en fin de fil (ex. écran de clôture). */
  footer?: ReactNode;
}

/**
 * Écran d'entretien : progression, notes de l'assistant, puis la question courante en grande
 * « carte de sous-titre » (data-subtitle : même texte que celui lu à voix haute). Les échanges
 * passés sont repliés au-dessus.
 */
export default function InterviewChat({ lang, messages, questionIndex, totalQuestions, closed, voice, footer }: Props) {
  const cardRef = useRef<HTMLDivElement>(null);

  const last = messages[messages.length - 1];
  const current = !closed && last?.kind === "question" ? last : null;
  const rest = current ? messages.slice(0, -1) : messages;
  // Les remarques de l'assistant juste avant la question (reformulation, rappel) restent visibles.
  let split = rest.length;
  while (current && split > 0 && rest[split - 1].kind === "info") split--;
  const history = current ? rest.slice(0, split) : rest;
  const notes = current ? rest.slice(split) : [];
  const answers = history.filter((m) => m.role === "candidat").length;

  const currentId = current?.id;
  useEffect(() => {
    if (!currentId) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    cardRef.current?.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
  }, [currentId]);

  return (
    <div className="flex flex-col gap-4">
      {current && questionIndex ? <QuestionProgress lang={lang} index={questionIndex} totalQuestions={totalQuestions} /> : null}

      {history.length > 0 ? (
        <details className="group rounded-lg border border-line bg-surface shadow-label">
          <summary className="flex min-h-touch cursor-pointer list-none items-center justify-between gap-3 px-4 text-small font-medium text-ink [&::-webkit-details-marker]:hidden">
            <span className="flex items-center gap-2">
              <Icon name="list" size={18} className="text-ink-mute" />
              {t(lang, "historyTitle")}
              {answers > 0 ? (
                <span className="rounded-sm bg-sunken px-1.5 font-mono text-micro text-ink-soft">
                  {answers}
                </span>
              ) : null}
            </span>
            <Icon
              name="down"
              size={18}
              className="text-ink-mute transition-transform duration-150 group-open:rotate-180"
            />
          </summary>
          <ol className="flex flex-col gap-3 border-t-2 border-dashed border-line-strong px-4 py-3">
            {history.map((m) =>
              m.role === "candidat" ? (
                <li key={m.id} className="ml-5 border-l-4 border-signal pl-3">
                  <Label as="p" className="!text-micro">
                    {t(lang, "historyAnswerLabel")}
                  </Label>
                  <p className="mt-0.5 whitespace-pre-wrap break-words text-small text-ink">{m.texte}</p>
                </li>
              ) : (
                <li key={m.id}>
                  <Label as="p" className="!text-micro">
                    {t(lang, "assistant")}
                  </Label>
                  <p className="mt-0.5 whitespace-pre-wrap break-words text-small text-ink-soft">
                    {m.texte}
                  </p>
                </li>
              ),
            )}
          </ol>
        </details>
      ) : null}

      {notes.map((m) => (
        <p
          key={m.id}
          className="whitespace-pre-wrap break-words rounded border border-neutral-line bg-neutral-bg px-3 py-2 text-small text-neutral"
        >
          <span className="sr-only">{t(lang, "assistant")} : </span>
          {m.texte}
        </p>
      ))}

      {/* Région vivante stable : la nouvelle question est annoncée quand son contenu change. */}
      <div aria-live="polite">
        {current ? (
          <section
            key={current.id}
            ref={cardRef}
            aria-label={`${t(lang, "questionLabel")} ${questionIndex ?? ""}`}
            data-speaking={voice?.playing ? "true" : undefined}
            className="relative scroll-mt-3 animate-rise overflow-hidden rounded-lg border-2 border-ink bg-surface shadow-lift"
          >
            <div className={`absolute inset-y-0 left-0 w-2.5 ${voice?.playing ? "hazard" : "bg-signal"}`} aria-hidden="true" />
            {voice?.active ? (
              <div className="ml-2.5 flex items-center justify-between gap-3 border-b-2 border-dashed border-line-strong px-4 py-2">
                <span className="flex min-w-0 items-center gap-3 text-small font-medium text-ink-soft">
                  <Waveform active={voice.playing} />
                  <span aria-hidden="true" className="truncate">
                    {voice.loading
                      ? t(lang, "speakerLoading")
                      : voice.playing
                        ? t(lang, "speakerPlaying")
                        : ""}
                  </span>
                </span>
                <Button
                  size="sm"
                  icon="volume"
                  onClick={voice.onReplay}
                  disabled={voice.loading}
                  aria-label={t(lang, "replayLabel")}
                >
                  {t(lang, "replay")}
                </Button>
              </div>
            ) : null}
            <p
              data-subtitle=""
              className="ml-2.5 whitespace-pre-wrap break-words px-4 py-5 text-[1.375rem] font-medium leading-[1.9rem] text-ink sm:px-6 sm:text-[1.625rem] sm:leading-[2.25rem]"
            >
              {current.texte}
            </p>
            <div className="ml-2.5 flex items-center justify-between border-t-2 border-dashed border-line-strong px-4 py-1.5" aria-hidden="true">
              <span className="font-mono text-micro uppercase tracking-wider text-ink-mute">
                Q-{String(questionIndex ?? 0).padStart(2, "0")}
              </span>
              <span className="barcode h-3 w-24" />
            </div>
          </section>
        ) : null}
      </div>

      {footer}
    </div>
  );
}
