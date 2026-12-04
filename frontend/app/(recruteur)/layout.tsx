import type { ReactNode } from "react";
import HealthBanner from "@/components/HealthBanner";
import RecruiterNav from "@/components/RecruiterNav";

export default function RecruteurLayout({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-screen">
      <a
        href="#contenu"
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded focus:bg-signal focus:px-4 focus:py-2 focus:font-medium focus:text-ink"
      >
        Aller au contenu
      </a>
      <HealthBanner />
      <header className="sticky top-0 z-30 bg-ink text-ink-inverse">
        <div className="hazard h-1.5" aria-hidden="true" />
        <div className="mx-auto flex max-w-page flex-col gap-1 px-4 py-2 sm:flex-row sm:items-center sm:justify-between sm:gap-6 lg:px-8">
          <div className="flex items-baseline gap-3">
            <span className="font-display text-2xl font-bold uppercase tracking-[0.14em]">Orvane</span>
            <span className="hidden border-l border-ink-mute pl-3 text-small text-line sm:inline">
              Quai de tri&nbsp;· recrutement logistique
            </span>
          </div>
          <RecruiterNav />
        </div>
      </header>
      <main id="contenu" className="mx-auto max-w-page px-4 py-6 sm:py-8 lg:px-8">
        {children}
      </main>
      <footer className="mx-auto max-w-page px-4 pb-8 pt-4 lg:px-8">
        <p className="border-t-2 border-dashed border-line-strong pt-3 text-small text-ink-mute">
          L&apos;outil lit, classe et recommande. La décision reste toujours celle du recruteur.
        </p>
      </footer>
    </div>
  );
}
