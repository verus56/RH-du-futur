"use client";

import { useCallback, useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import type { Colonne } from "@/lib/types";
import { COLONNES } from "@/lib/kanbanTexts";
import { KanbanColonne, ORDRE_COLONNES } from "./KanbanBoard";
import type { ColonneCommuneProps } from "./types";

const CLE_STOCKAGE = "kanban-onglet";
const PREFIXE_HASH = "#colonne=";

function lireOnglet(): Colonne | null {
  const hash = window.location.hash;
  if (hash.startsWith(PREFIXE_HASH)) {
    const v = hash.slice(PREFIXE_HASH.length) as Colonne;
    if (ORDRE_COLONNES.includes(v)) return v;
  }
  try {
    const v = window.sessionStorage.getItem(CLE_STOCKAGE) as Colonne | null;
    if (v && ORDRE_COLONNES.includes(v)) return v;
  } catch {
    /* stockage indisponible */
  }
  return null;
}

/** Onglets de colonne pour les écrans étroits : une colonne à la fois, onglet actif mémorisé. */
export default function KanbanTabs({ colonnes }: { colonnes: Record<Colonne, ColonneCommuneProps> }) {
  const id = useId();
  const [actif, setActif] = useState<Colonne>("tri");
  const onglets = useRef<Partial<Record<Colonne, HTMLButtonElement | null>>>({});

  useEffect(() => {
    const m = lireOnglet();
    if (m) setActif(m);
  }, []);

  const choisir = useCallback((col: Colonne, focus = false) => {
    setActif(col);
    try {
      window.sessionStorage.setItem(CLE_STOCKAGE, col);
      window.history.replaceState(null, "", `${PREFIXE_HASH}${col}`);
    } catch {
      /* ignoré */
    }
    if (focus) onglets.current[col]?.focus();
  }, []);

  function clavier(e: KeyboardEvent, index: number) {
    const n = ORDRE_COLONNES.length;
    let cible: number | null = null;
    if (e.key === "ArrowRight") cible = (index + 1) % n;
    else if (e.key === "ArrowLeft") cible = (index - 1 + n) % n;
    else if (e.key === "Home") cible = 0;
    else if (e.key === "End") cible = n - 1;
    if (cible === null) return;
    e.preventDefault();
    choisir(ORDRE_COLONNES[cible], true);
  }

  return (
    <div data-testid="kanban-tabs">
      <div
        role="tablist"
        aria-label="Colonnes du tableau"
        className="sticky top-0 z-20 -mx-1 mb-3 flex gap-1 border-b border-line-strong bg-surface px-1 py-1"
      >
        {ORDRE_COLONNES.map((col, i) => {
          const selection = col === actif;
          return (
            <button
              key={col}
              ref={(el) => {
                onglets.current[col] = el;
              }}
              type="button"
              role="tab"
              id={`${id}-tab-${col}`}
              aria-selected={selection}
              aria-controls={`${id}-panel-${col}`}
              tabIndex={selection ? 0 : -1}
              onClick={() => choisir(col)}
              onKeyDown={(e) => clavier(e, i)}
              className={`flex min-h-touch min-w-0 flex-1 flex-col items-center justify-center rounded px-1 py-1 text-center text-small font-medium leading-tight ${
                selection ? "bg-ink text-surface" : "bg-sunken text-ink"
              }`}
            >
              <span className="break-words">{COLONNES[col]}</span>
              <span className="font-mono" data-testid={`onglet-compteur-${col}`}>
                ({colonnes[col].total ?? colonnes[col].candidats.length})
              </span>
            </button>
          );
        })}
      </div>
      <div
        role="tabpanel"
        id={`${id}-panel-${actif}`}
        aria-labelledby={`${id}-tab-${actif}`}
        className="min-w-0"
      >
        <KanbanColonne colonne={actif} {...colonnes[actif]} />
      </div>
    </div>
  );
}
