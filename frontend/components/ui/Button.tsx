import Link from "next/link";
import type { AnchorHTMLAttributes, ButtonHTMLAttributes, ReactNode } from "react";
import Icon, { Spinner, type IconName } from "./Icon";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";
type Size = "md" | "sm";

const VARIANT: Record<ButtonVariant, string> = {
  // Jaune de marquage + encre : l'action principale, une seule par zone
  primary: "bg-signal text-ink border-ink hover:bg-signal-deep shadow-label active:translate-y-px",
  secondary: "bg-surface text-ink border-line-strong hover:bg-sunken active:translate-y-px",
  ghost: "bg-transparent text-ink border-transparent hover:bg-sunken",
  danger: "bg-surface text-danger border-danger-line hover:bg-danger-bg",
};

const SIZE: Record<Size, string> = {
  md: "min-h-touch px-4 text-body",
  sm: "min-h-touch px-3 text-small sm:min-h-9", // 44 px au tactile, 36 px à la souris
};

export function buttonClasses(variant: ButtonVariant = "secondary", size: Size = "md", full = false) {
  return `inline-flex select-none items-center justify-center gap-2 rounded border font-medium transition-[background-color,transform,box-shadow] duration-150 disabled:cursor-not-allowed disabled:opacity-50 disabled:shadow-none disabled:active:translate-y-0 ${VARIANT[variant]} ${SIZE[size]} ${full ? "w-full" : ""}`;
}

interface CommonProps {
  variant?: ButtonVariant;
  size?: Size;
  icon?: IconName;
  full?: boolean;
}

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement>, CommonProps {
  loading?: boolean;
  children: ReactNode;
}

export function Button({
  variant = "secondary",
  size = "md",
  icon,
  full,
  loading,
  children,
  className,
  type = "button",
  disabled,
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={`${buttonClasses(variant, size, full)} ${className ?? ""}`}
      {...rest}
    >
      {loading ? <Spinner /> : icon ? <Icon name={icon} /> : null}
      {children}
    </button>
  );
}

interface LinkButtonProps extends Omit<AnchorHTMLAttributes<HTMLAnchorElement>, "href">, CommonProps {
  href: string;
  /** Lien externe / autre onglet : balise <a> native avec rel sécurisé. */
  external?: boolean;
  children: ReactNode;
}

export function LinkButton({
  href,
  external,
  variant = "secondary",
  size = "md",
  icon,
  full,
  children,
  className,
  ...rest
}: LinkButtonProps) {
  const cls = `${buttonClasses(variant, size, full)} no-underline ${className ?? ""}`;
  const inner = (
    <>
      {icon && <Icon name={icon} />}
      {children}
    </>
  );
  if (external) {
    return (
      <a href={href} target="_blank" rel="noopener noreferrer" className={cls} {...rest}>
        {inner}
      </a>
    );
  }
  return (
    <Link href={href} className={cls} {...rest}>
      {inner}
    </Link>
  );
}
