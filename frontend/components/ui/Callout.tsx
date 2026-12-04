import type { ReactNode } from "react";
import Icon, { type IconName } from "./Icon";
import type { Tone } from "./Badge";

const BOX: Record<Exclude<Tone, "signal">, string> = {
  ok: "border-ok-line bg-ok-bg text-ok",
  warn: "border-warn-line bg-warn-bg text-warn",
  danger: "border-danger-line bg-danger-bg text-danger",
  info: "border-info-line bg-info-bg text-info",
  neutral: "border-neutral-line bg-neutral-bg text-neutral",
};
const ICON: Record<Exclude<Tone, "signal">, IconName> = {
  ok: "check",
  warn: "alert",
  danger: "alert",
  info: "info",
  neutral: "info",
};

/**
 * Message en ligne. `role="alert"` pour les erreurs, `status` pour les confirmations ;
 * l'icône et le texte portent le sens, pas seulement la couleur.
 */
export function Callout({
  tone = "info",
  title,
  children,
  role,
  className = "",
  ...rest
}: {
  tone?: Exclude<Tone, "signal">;
  title?: string;
  children?: ReactNode;
  role?: "alert" | "status";
  className?: string;
  "data-testid"?: string;
}) {
  return (
    <div
      role={role ?? (tone === "danger" ? "alert" : undefined)}
      className={`flex gap-3 rounded border p-3 text-small ${BOX[tone]} ${className}`}
      {...rest}
    >
      <Icon name={ICON[tone]} size={20} className="mt-0.5" />
      <div className="min-w-0">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div className={title ? "mt-0.5" : ""}>{children}</div>}
      </div>
    </div>
  );
}

/** Retour d'action discret (confirmation / erreur) sous un bouton. */
export function InlineFeedback({ error, info }: { error?: string | null; info?: string | null }) {
  return (
    <div aria-live="polite" className="min-h-0">
      {error && (
        <p role="alert" className="mt-2 flex items-start gap-2 text-small font-medium text-danger">
          <Icon name="alert" size={16} className="mt-0.5" />
          {error}
        </p>
      )}
      {info && !error && (
        <p role="status" className="mt-2 flex items-start gap-2 text-small font-medium text-ok">
          <Icon name="check" size={16} className="mt-0.5" />
          {info}
        </p>
      )}
    </div>
  );
}
