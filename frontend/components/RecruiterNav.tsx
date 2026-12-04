"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const LINKS = [
  { href: "/", label: "Offres", actif: (p: string) => p === "/" || (p.startsWith("/offres/") && p.length > 8) || p.startsWith("/candidats") },
  { href: "/offres", label: "Nouvelle offre", actif: (p: string) => p === "/offres" },
];

export default function RecruiterNav() {
  const pathname = usePathname();
  return (
    <nav aria-label="Navigation principale" className="-mx-2 flex gap-1 sm:mx-0">
      {LINKS.map(({ href, label, actif }) => {
        const courant = actif(pathname);
        return (
          <Link
            key={href}
            href={href}
            aria-current={courant ? "page" : undefined}
            className={`flex min-h-touch items-center border-b-4 px-3 text-small font-medium no-underline transition-colors ${
              courant
                ? "border-signal text-ink-inverse"
                : "border-transparent text-line hover:text-ink-inverse"
            }`}
          >
            {label}
          </Link>
        );
      })}
    </nav>
  );
}
