"use client";

import { useState } from "react";
import type { NiveauCritere, OffreDetail } from "@/lib/types";
import OffreTitreForm from "./OffreTitreForm";
import { Badge, type Tone } from "./ui/Badge";
import { Button } from "./ui/Button";
import { Label, RefCode, refOffre } from "./ui/Card";
import Icon from "./ui/Icon";
import { Skeleton } from "./ui/Skeleton";

const NIVEAUX: Record<NiveauCritere, { titre: string; tone: Tone }> = {
  eliminatoire: { titre: "Éliminatoires", tone: "danger" },
  important: { titre: "Importants", tone: "warn" },
  apprecie: { titre: "Appréciés", tone: "info" },
};

/** En-tête d'une offre : référence, titre renommable et récapitulatif des critères. */
export default function OffreEntete({
  offreId,
  offre,
  onOffre,
}: {
  offreId: string;
  offre: OffreDetail | null;
  onOffre: (o: OffreDetail) => void;
}) {
  const [renommage, setRenommage] = useState(false);
  return (
    <header className="border-b-2 border-ink pb-4">
      <div className="flex items-center gap-2">
        <Label>Offre</Label>
        <RefCode>{offre?.reference || refOffre(offreId)}</RefCode>
      </div>
      {offre && renommage ? (
        <OffreTitreForm
          offre={offre}
          onSaved={(o) => {
            onOffre(o);
            setRenommage(false);
          }}
          onCancel={() => setRenommage(false)}
        />
      ) : offre ? (
        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1">
          <h1>{offre.titre ?? "Offre"}</h1>
          <Button size="sm" variant="ghost" icon="edit" onClick={() => setRenommage(true)}>
            Modifier le titre
          </Button>
        </div>
      ) : (
        <div className="mt-2" aria-hidden="true">
          <Skeleton className="h-9 w-2/3 max-w-md" />
        </div>
      )}
      {offre && offre.criteres.length > 0 && (
        <details className="group mt-3 rounded border border-line bg-surface">
          <summary className="flex min-h-touch cursor-pointer list-none items-center justify-between gap-2 px-3 text-small font-medium [&::-webkit-details-marker]:hidden">
            <span>Critères de l&apos;offre ({offre.criteres.length})</span>
            <Icon name="down" className="transition-transform duration-150 group-open:rotate-180" />
          </summary>
          <div className="grid gap-4 border-t border-line p-3 sm:grid-cols-3">
            {(Object.keys(NIVEAUX) as NiveauCritere[]).map((n) => {
              const items = offre.criteres.filter((c) => c.niveau === n);
              if (items.length === 0) return null;
              return (
                <div key={n}>
                  <Badge tone={NIVEAUX[n].tone}>{NIVEAUX[n].titre}</Badge>
                  <ul className="mt-2 list-disc space-y-1 pl-5 text-small text-ink-soft">
                    {items.map((c) => (
                      <li key={c.id}>{c.libelle}</li>
                    ))}
                  </ul>
                </div>
              );
            })}
          </div>
        </details>
      )}
    </header>
  );
}
