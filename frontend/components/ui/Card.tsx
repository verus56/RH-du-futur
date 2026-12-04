import type { ElementType, HTMLAttributes, ReactNode } from "react";

/** Carte : papier clair, filet net, ombre de relief minimale. */
export function Card({
  as: Tag = "div",
  className = "",
  ...rest
}: HTMLAttributes<HTMLElement> & { as?: ElementType }) {
  return (
    <Tag
      className={`rounded-lg border border-line bg-surface shadow-label ${className}`}
      {...rest}
    />
  );
}

/** Étiquette de section : petit libellé en capitales, comme un intitulé de bordereau. */
export function Label({
  children,
  className = "",
  as: Tag = "p",
  ...rest
}: HTMLAttributes<HTMLElement> & { as?: ElementType; children: ReactNode }) {
  return (
    <Tag
      className={`font-display text-small font-semibold uppercase tracking-[0.12em] text-ink-mute ${className}`}
      {...rest}
    >
      {children}
    </Tag>
  );
}

/** Référence estampillée (mono) : ORV-…, CV-… */
export function RefCode({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <span className={`font-mono text-micro font-medium tracking-wider text-ink-mute ${className}`}>
      {children}
    </span>
  );
}

/** Références lisibles dérivées des identifiants (purement cosmétique). */
export const refCandidat = (id: string) => `CV-${id.replace(/-/g, "").slice(0, 6).toUpperCase()}`;
export const refOffre = (id: string) => `ORV-${id.replace(/-/g, "").slice(0, 4).toUpperCase()}`;
