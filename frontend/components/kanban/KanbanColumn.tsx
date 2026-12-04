"use client";

import { useId, useState, type ReactNode } from "react";
import type { CandidatResume, Colonne, VerdictCode } from "@/lib/types";
import { COLONNES, ETAT_VIDE_SOUS_GROUPE, ETATS_VIDES, SOUS_GROUPES_TRI } from "@/lib/kanbanTexts";
import { Button } from "../ui/Button";
import { EmptyState } from "../ui/EmptyState";
import type { ColonneCommuneProps } from "./types";

export const PAR_PAGE = 20;

const BARRES: Record<Colonne, string> = {
  tri: "border-t-info",
  entretien: "border-t-signal",
  decision: "border-t-ink",
};

const VERDICTS: VerdictCode[] = ["a_rencontrer", "a_examiner", "non_retenu"];

export type FiltreVerdict = "tous" | VerdictCode;

/** Filtre un groupe de candidats selon le verdict (suggestion du système). */
export function filtrer(items: CandidatResume[], filtre: FiltreVerdict): CandidatResume[] {
  return filtre === "tous" ? items : items.filter((c) => c.groupe === filtre);
}

/** Coque d'une colonne : région nommée, en-tête collant, compteur, corps défilant. */
export function KanbanColumn({
  colonne,
  total,
  filtre,
  onFiltre,
  filtrable,
  consigne,
  vide,
  entete,
  children,
}: {
  colonne: Colonne;
  /** Total de la colonne (compteur serveur). */
  total: number;
  filtre: FiltreVerdict;
  onFiltre: (f: FiltreVerdict) => void;
  /** Vrai quand la colonne contient plus de PAR_PAGE candidats. */
  filtrable: boolean;
  consigne: string;
  /** Vrai quand la colonne ne contient aucun candidat. */
  vide: boolean;
  /** Contenu additionnel de l'en-tête collant (barre de filtre de la colonne Tri). */
  entete?: ReactNode;
  children: ReactNode;
}) {
  const id = useId();
  const titreId = `${id}-titre`;
  const filtreId = `${id}-filtre`;
  return (
    <section
      role="region"
      aria-labelledby={titreId}
      tabIndex={0}
      data-testid={`colonne-${colonne}`}
      className={`flex min-h-0 min-w-0 flex-col overflow-y-auto rounded-lg border border-t-[6px] border-line bg-sunken ${BARRES[colonne]} lg:h-[min(78dvh,60rem)]`}
    >
      <header className="sticky top-0 z-10 border-b border-line-strong bg-sunken px-3 pb-2 pt-3">
        <div className="flex items-end justify-between gap-3">
          <h2 id={titreId} className="text-h3">
            {COLONNES[colonne]}
          </h2>
          <span
            className="font-display text-numeral font-semibold leading-none"
            aria-label={`${total} candidat${total > 1 ? "s" : ""}`}
            data-testid={`compteur-${colonne}`}
          >
            {total}
          </span>
        </div>
        <p className="mt-1 text-small text-ink-soft">{consigne}</p>
        {entete}
        {filtrable && (
          <div className="mt-2 flex items-center gap-2">
            <label htmlFor={filtreId} className="text-small font-medium text-ink-soft">
              Verdict suggéré
            </label>
            <select
              id={filtreId}
              value={filtre}
              onChange={(e) => onFiltre(e.target.value as FiltreVerdict)}
              className="min-h-touch rounded border border-line-strong bg-surface px-2 text-small sm:min-h-9"
            >
              <option value="tous">Tous</option>
              {VERDICTS.map((v) => (
                <option key={v} value={v}>
                  {SOUS_GROUPES_TRI[v]}
                </option>
              ))}
            </select>
          </div>
        )}
      </header>
      <div className="flex-1 space-y-4 p-3">
        {vide ? (
          <EmptyState compact icon="box" title="Colonne vide">
            {ETATS_VIDES[colonne]}
          </EmptyState>
        ) : (
          children
        )}
      </div>
    </section>
  );
}

/** Liste paginée : 20 cartes, puis « Afficher N de plus ». */
export function ListeCartes({
  items,
  rendu,
  vide = ETAT_VIDE_SOUS_GROUPE,
}: {
  items: CandidatResume[];
  rendu: (c: CandidatResume) => ReactNode;
  vide?: string;
}) {
  const [limite, setLimite] = useState(PAR_PAGE);
  if (items.length === 0) return <p className="text-small text-ink-mute">{vide}</p>;
  const affiches = items.slice(0, limite);
  const restants = items.length - affiches.length;
  return (
    <>
      <ul className="space-y-3">{affiches.map(rendu)}</ul>
      {restants > 0 && (
        <Button size="sm" full className="mt-3" onClick={() => setLimite(limite + PAR_PAGE)}>
          Afficher {Math.min(PAR_PAGE, restants)} de plus ({restants} restants)
        </Button>
      )}
    </>
  );
}

/** Sous-groupe nommé : titre de section, compteur, contenu. */
export function SousGroupe({
  titre,
  compteur,
  filtre,
  children,
  accent = "border-line-strong",
}: {
  titre: string;
  compteur: ReactNode;
  filtre?: boolean;
  children: ReactNode;
  accent?: string;
}) {
  const id = useId();
  return (
    <section aria-labelledby={id} className={`border-l-4 pl-3 ${accent}`}>
      <h3 id={id} className="mb-2 flex items-center gap-2 text-body">
        {titre}
        <span className="font-mono text-small text-ink-soft" data-filtre={filtre || undefined}>
          {compteur}
        </span>
      </h3>
      {children}
    </section>
  );
}

/** Compteur d'un sous-groupe : total serveur, ou « n sur total » sous filtre. */
export function formaterCompteur(affiches: number, total: number, filtre: FiltreVerdict): string {
  return filtre === "tous" ? String(total) : `${affiches} sur ${total}`;
}

export type { ColonneCommuneProps };
