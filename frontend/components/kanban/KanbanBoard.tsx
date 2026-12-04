"use client";

import { useLayoutEffect, useRef, useState, useEffect } from "react";
import type { CandidatResume, Colonne } from "@/lib/types";
import { useAnnonceDeplacements } from "@/lib/useAnnonceDeplacements";
import CarteKanban from "./CarteKanban";
import ColonneDecision from "./ColonneDecision";
import ColonneEntretien from "./ColonneEntretien";
import ColonneTri from "./ColonneTri";
import KanbanTabs from "./KanbanTabs";
import type { CarteActions, CarteComposant, ColonneCommuneProps } from "./types";

export const ORDRE_COLONNES: Colonne[] = ["tri", "entretien", "decision"];

export interface KanbanBoardProps {
  candidats: CandidatResume[];
  offreId?: string;
  /** compteurs_colonnes de la liste (totaux hors filtres). */
  compteursColonnes?: Record<string, number>;
  /** compteurs_sous_groupes de la liste, clé « colonne.sous_groupe ». */
  compteursSousGroupes?: Record<string, number>;
  actions?: CarteActions;
  occupes?: ReadonlySet<string>;
  relances?: ReadonlySet<string>;
  /** Carte candidat ; CarteKanban (une carte par colonne) par défaut. */
  Carte?: CarteComposant;
  /** Message d'erreur d'action (409, etc.), annoncé en role=alert. */
  erreur?: string | null;
}

/** Une colonne seule : permet aux onglets mobiles d'envelopper les mêmes composants. */
export function KanbanColonne({ colonne, ...props }: ColonneCommuneProps & { colonne: Colonne }) {
  if (colonne === "tri") return <ColonneTri {...props} />;
  if (colonne === "entretien") return <ColonneEntretien {...props} />;
  return <ColonneDecision {...props} />;
}

/** Partage les candidats par colonne (candidat.colonne, « tri » par défaut). */
export function colonnesProps(p: KanbanBoardProps): Record<Colonne, ColonneCommuneProps> {
  const commun = {
    offreId: p.offreId,
    actions: p.actions ?? {},
    occupes: p.occupes,
    relances: p.relances,
    compteursSousGroupes: p.compteursSousGroupes,
    Carte: p.Carte ?? CarteKanban,
  };
  const de = (col: Colonne): ColonneCommuneProps => {
    const items = p.candidats.filter((c) => (c.colonne ?? "tri") === col);
    return { ...commun, candidats: items, total: p.compteursColonnes?.[col] ?? items.length };
  };
  return { tri: de("tri"), entretien: de("entretien"), decision: de("decision") };
}

/** Vrai sous 768 px (onglets). Faux avant le montage pour rester cohérent avec le rendu serveur. */
function useEcranEtroit(): boolean {
  const [etroit, setEtroit] = useState(false);
  useEffect(() => {
    const mq = window.matchMedia("(max-width: 767px)");
    const maj = () => setEtroit(mq.matches);
    maj();
    mq.addEventListener("change", maj);
    return () => mq.removeEventListener("change", maj);
  }, []);
  return etroit;
}

interface PositionFocus {
  suivants: string[];
  precedents: string[];
  colonne: string | null;
}

/** Tableau Kanban : trois colonnes au bureau, onglets sous 768 px, annonces et focus gérés. */
export default function KanbanBoard(props: KanbanBoardProps) {
  const cols = colonnesProps(props);
  const etroit = useEcranEtroit();
  const annonce = useAnnonceDeplacements(props.candidats);
  const racine = useRef<HTMLDivElement>(null);
  const position = useRef<PositionFocus | null>(null);

  // Mémorise la position du focus dans la colonne pour la restaurer si la carte la quitte.
  function memoriser(e: React.FocusEvent) {
    const carte = (e.target as HTMLElement).closest<HTMLElement>("[data-candidat]");
    if (!carte) {
      position.current = null;
      return;
    }
    const liste = Array.from(carte.parentElement?.querySelectorAll<HTMLElement>(":scope > [data-candidat]") ?? []);
    const i = liste.indexOf(carte);
    position.current = {
      suivants: liste.slice(i + 1).map((el) => el.dataset.candidat ?? ""),
      precedents: liste.slice(0, i).reverse().map((el) => el.dataset.candidat ?? ""),
      colonne: carte.closest<HTMLElement>("[data-testid^='colonne-']")?.dataset.testid ?? null,
    };
  }

  useLayoutEffect(() => {
    const pos = position.current;
    const zone = racine.current;
    if (!pos || !zone) return;
    const actif = document.activeElement;
    if (actif && actif !== document.body && zone.contains(actif)) return;
    for (const id of [...pos.suivants, ...pos.precedents]) {
      const lien = zone.querySelector<HTMLElement>(`[data-candidat="${CSS.escape(id)}"] a`);
      if (lien) {
        lien.focus();
        return;
      }
    }
    if (pos.colonne) zone.querySelector<HTMLElement>(`[data-testid="${pos.colonne}"]`)?.focus();
    position.current = null;
  }, [props.candidats]);

  return (
    <div ref={racine} onFocusCapture={memoriser} data-testid="kanban-board-zone">
      <div aria-live="polite" aria-atomic="true" className="sr-only" data-testid="annonce-deplacement">
        {annonce}
      </div>
      {props.erreur && (
        <p role="alert" className="mb-3 text-small font-medium text-danger" data-testid="kanban-erreur">
          {props.erreur}
        </p>
      )}
      {etroit ? (
        <KanbanTabs colonnes={cols} />
      ) : (
        <div className="grid items-start gap-4 lg:grid-cols-3" data-testid="kanban-board">
          {ORDRE_COLONNES.map((col) => (
            <KanbanColonne key={col} colonne={col} {...cols[col]} />
          ))}
        </div>
      )}
    </div>
  );
}
