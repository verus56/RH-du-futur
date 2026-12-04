"use client";

import Icon, { type IconName } from "@/components/ui/Icon";

interface Props {
  icon: IconName;
  title: string;
  hint: string;
  onClick: () => void;
  primary?: boolean;
  /** Raison affichée à la place de l'aide quand le choix est indisponible. */
  unavailableReason?: string | null;
  busy?: boolean;
  /** Identifiant stable pour les tests et aria-describedby. */
  id: string;
}

/**
 * Gros choix tactile (>= 80 px de haut) : « Répondre à voix haute » / « Répondre par écrit ».
 * Indisponible = aria-disabled (reste atteignable au clavier, la raison est lue) et aspect creux.
 */
export default function ChoiceCard({ icon, title, hint, onClick, primary, unavailableReason, busy, id }: Props) {
  const off = !!unavailableReason || !!busy;
  const tone = unavailableReason
    ? "border-dashed border-line-strong bg-sunken text-ink-mute"
    : primary
      ? "border-ink bg-signal text-ink shadow-label hover:bg-signal-deep active:translate-y-px"
      : "border-ink bg-surface text-ink shadow-label hover:bg-sunken active:translate-y-px";
  return (
    <button
      type="button"
      id={id}
      aria-disabled={off || undefined}
      aria-describedby={`${id}-hint`}
      onClick={() => {
        if (!off) onClick();
      }}
      className={`flex min-h-[5rem] w-full items-center gap-4 rounded-lg border-2 p-4 text-left transition-[background-color,transform] duration-150 ${tone} ${
        off ? "cursor-not-allowed" : ""
      }`}
    >
      <span
        aria-hidden="true"
        className={`flex h-12 w-12 shrink-0 items-center justify-center rounded border-2 ${
          unavailableReason ? "border-line-strong bg-surface" : "border-ink bg-surface text-ink"
        }`}
      >
        <Icon name={icon} size={26} />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block font-display text-h3 font-semibold uppercase leading-tight">{title}</span>
        <span id={`${id}-hint`} className={`mt-0.5 block text-small ${unavailableReason ? "font-medium" : ""}`}>
          {unavailableReason ?? hint}
        </span>
      </span>
      {!unavailableReason ? <Icon name="chevron" size={22} className="shrink-0" /> : null}
    </button>
  );
}
