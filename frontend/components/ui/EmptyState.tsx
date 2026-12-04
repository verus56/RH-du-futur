import type { ReactNode } from "react";
import Icon, { type IconName } from "./Icon";

/** État vide : un « emplacement libre » pointillé, avec une phrase utile et une action. */
export function EmptyState({
  icon = "box",
  title,
  children,
  action,
  compact = false,
}: {
  icon?: IconName;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
  compact?: boolean;
}) {
  return (
    <div
      className={`flex flex-col items-center rounded-lg border-2 border-dashed border-line-strong text-center ${
        compact ? "gap-1 px-3 py-5" : "gap-2 px-6 py-10"
      }`}
    >
      <Icon name={icon} size={compact ? 22 : 30} className="text-ink-mute" />
      <p className="font-display text-h3 font-semibold uppercase text-ink">{title}</p>
      {children && <div className="max-w-prose text-small text-ink-soft">{children}</div>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}
