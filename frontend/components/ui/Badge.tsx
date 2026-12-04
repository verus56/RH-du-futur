import type { ReactNode } from "react";
import Icon, { type IconName } from "./Icon";

export type Tone = "ok" | "warn" | "danger" | "info" | "neutral" | "signal";

const TONE: Record<Tone, string> = {
  ok: "bg-ok-bg text-ok border-ok-line",
  warn: "bg-warn-bg text-warn border-warn-line",
  danger: "bg-danger-bg text-danger border-danger-line",
  info: "bg-info-bg text-info border-info-line",
  neutral: "bg-neutral-bg text-neutral border-neutral-line",
  signal: "bg-signal text-ink border-ink",
};

/** Pastille de statut : la couleur n'est jamais seule (libellé + icône optionnelle). */
export function Badge({
  tone = "neutral",
  icon,
  children,
  className = "",
}: {
  tone?: Tone;
  icon?: IconName;
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded-sm border px-2 py-0.5 text-micro font-semibold uppercase ${TONE[tone]} ${className}`}
    >
      {icon && <Icon name={icon} size={13} />}
      {children}
    </span>
  );
}

export { TONE as TONE_CLASSES };
