import type { ReactNode } from "react";
import { t, type Lang } from "@/lib/i18n";

interface Props {
  lang: Lang;
  children: ReactNode;
  /** Zone collée en bas (zone du pouce) : bouton d'enregistrement ou saisie. */
  dock?: ReactNode;
  /** Remplace le tampon du bandeau (page de lien invalide, bilingue). */
  stamp?: string;
}

/**
 * Cadre de la page candidat : bandeau minimal (marque + tampon), colonne centrée de 36 rem,
 * marges de sécurité (encoche, barre d'accueil) et zone du pouce en bas. Aucune navigation recruteur.
 */
export default function CandidateShell({ lang, children, dock, stamp }: Props) {
  return (
    <div className="flex min-h-[100dvh] flex-col">
      <a
        href="#contenu"
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded focus:bg-signal focus:px-4 focus:py-2 focus:font-medium focus:text-ink"
      >
        {t(lang, "skipToContent")}
      </a>
      <header className="border-b-2 border-ink bg-paper pt-[env(safe-area-inset-top)]">
        <div className="hazard h-1.5" aria-hidden="true" />
        <div className="safe-x mx-auto flex w-full max-w-xl items-center justify-between gap-3 py-2.5">
          <p className="flex items-baseline gap-2">
            <span className="font-display text-2xl font-bold uppercase tracking-[0.14em] text-ink">
              Orvane
            </span>
            <span className="sr-only">{t(lang, "brandName")}</span>
          </p>
          <span className="-rotate-2 rounded-sm border-2 border-ink px-2 py-0.5 font-mono text-micro font-medium uppercase tracking-wider text-ink">
            {stamp ?? t(lang, "stampLabel")}
          </span>
        </div>
      </header>
      <main
        id="contenu"
        tabIndex={-1}
        className="safe-x mx-auto flex w-full max-w-xl flex-1 flex-col py-5 outline-none sm:py-8"
      >
        {children}
      </main>
      {dock ? (
        <div className="sticky bottom-0 z-20 border-t-2 border-ink bg-surface pb-[max(0.75rem,env(safe-area-inset-bottom))] shadow-[0_-6px_14px_-10px_rgba(30,26,21,0.35)]">
          <div className="safe-x mx-auto w-full max-w-xl pt-3">{dock}</div>
        </div>
      ) : null}
    </div>
  );
}
