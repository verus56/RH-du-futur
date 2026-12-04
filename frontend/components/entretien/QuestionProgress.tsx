import { NB_QUESTIONS_FIXES, NB_QUESTIONS_MAX, t, type Lang } from "@/lib/i18n";

/**
 * Progression « question n sur 6 à 9 » (jamais un compte à rebours). Six cases pleines pour les
 * questions fixes, trois cases pointillées pour les questions complémentaires éventuelles.
 */
export default function QuestionProgress({
  lang,
  index,
  totalQuestions,
}: {
  lang: Lang;
  index: number;
  /** Total connu (backend) ; absent : repli sur la fourchette « 6 à 9 ». */
  totalQuestions?: number | null;
}) {
  const known = typeof totalQuestions === "number" && totalQuestions > 0 ? totalQuestions : null;
  const total = Math.max(known ?? NB_QUESTIONS_MAX, index);
  const totalText = known ? `${t(lang, "progressOf")} ${total}` : t(lang, "progressTotal");
  return (
    <div>
      <p className="flex items-baseline gap-2 font-display text-h3 font-semibold uppercase text-ink">
        <span>
          {t(lang, "questionLabel")} <span className="text-h2">{index}</span>
        </span>
        <span className="text-small font-medium normal-case tracking-normal text-ink-mute">
          {totalText}
        </span>
      </p>
      <div
        role="progressbar"
        aria-label={t(lang, "progressLabel")}
        aria-valuemin={1}
        aria-valuemax={total}
        aria-valuenow={index}
        aria-valuetext={`${t(lang, "questionLabel")} ${index} ${totalText}`}
        className="mt-2 flex gap-1"
      >
        {Array.from({ length: total }, (_, i) => i + 1).map((n) => {
          const optional = n > NB_QUESTIONS_FIXES;
          const cls =
            n < index
              ? "border-ink bg-ink"
              : n === index
                ? "border-ink bg-signal"
                : optional
                  ? "border-dashed border-line-strong bg-transparent"
                  : "border-line-strong bg-sunken";
          return <span key={n} className={`h-2.5 flex-1 rounded-sm border-2 ${cls}`} />;
        })}
      </div>
    </div>
  );
}
