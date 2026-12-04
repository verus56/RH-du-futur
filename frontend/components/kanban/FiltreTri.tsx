"use client";

import { FILTRE_TRI, formaterAffiches } from "@/lib/kanbanTexts";

export type FiltreTriValeur = "tous" | "a_rencontrer" | "a_examiner" | "non_retenu";

export const FILTRES_TRI: FiltreTriValeur[] = ["tous", "a_rencontrer", "a_examiner", "non_retenu"];

export const cleFiltreTri = (offreId: string) => `kanban-filtre-tri:${offreId}`;

export function lireFiltreTri(offreId: string | undefined): FiltreTriValeur {
  if (!offreId) return "tous";
  try {
    const v = window.sessionStorage.getItem(cleFiltreTri(offreId)) as FiltreTriValeur | null;
    if (v && FILTRES_TRI.includes(v)) return v;
  } catch {
    /* stockage indisponible */
  }
  return "tous";
}

export function ecrireFiltreTri(offreId: string | undefined, v: FiltreTriValeur) {
  if (!offreId) return;
  try {
    window.sessionStorage.setItem(cleFiltreTri(offreId), v);
  } catch {
    /* ignoré */
  }
}

/**
 * Filtre de la colonne « Tri des CV » : menu déroulant sur une seule ligne, avec le compteur
 * de chaque verdict. Région à annonce polie pour le nombre de candidats affichés.
 */
export default function FiltreTri({
  valeur,
  onChange,
  compteurs,
  affiches,
  annonce,
}: {
  valeur: FiltreTriValeur;
  onChange: (v: FiltreTriValeur) => void;
  compteurs: Record<FiltreTriValeur, number>;
  /** Nombre de candidats actuellement affichés (annonce vocale). */
  affiches: number;
  /** Texte de la région à annonce polie (renseigné au changement de filtre). */
  annonce: string;
}) {
  return (
    <div className="mt-1 flex justify-end" data-testid="filtre-tri">
      <select
        aria-label={FILTRE_TRI.titre}
        value={valeur}
        onChange={(e) => onChange(e.target.value as FiltreTriValeur)}
        className="h-7 max-w-full rounded border border-line-strong bg-surface px-1.5 text-micro font-semibold text-ink"
      >
        {FILTRES_TRI.map((f) => (
          <option key={f} value={f} data-testid={`filtre-tri-${f}`}>
            {`${FILTRE_TRI.libelles[f]} (${compteurs[f]})`}
          </option>
        ))}
      </select>
      <p className="sr-only" aria-live="polite" aria-atomic="true" data-testid="filtre-tri-annonce">
        {annonce}
      </p>
      <span className="sr-only" data-testid="filtre-tri-resume">
        {formaterAffiches(affiches)}
      </span>
    </div>
  );
}
