"use client";

import { useState, type FormEvent } from "react";
import { renommerOffre } from "@/lib/api";
import type { OffreDetail } from "@/lib/types";
import { Button } from "./ui/Button";
import { Field, TextInput } from "./ui/Field";
import { InlineFeedback } from "./ui/Callout";

/** Renommage en ligne d'une offre : titre du poste et référence (PUT /api/offres/{id}). */
export default function OffreTitreForm({
  offre,
  onSaved,
  onCancel,
  idPrefix = "renommer",
}: {
  offre: { id: string; titre: string | null; reference?: string | null };
  onSaved: (o: OffreDetail) => void;
  onCancel: () => void;
  idPrefix?: string;
}) {
  const [titre, setTitre] = useState(offre.titre ?? "");
  const [reference, setReference] = useState(offre.reference ?? "");
  const [occupe, setOccupe] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  const idTitre = `${idPrefix}-titre-${offre.id}`;
  const idRef = `${idPrefix}-ref-${offre.id}`;

  async function enregistrer(e: FormEvent) {
    e.preventDefault();
    e.stopPropagation();
    if (!titre.trim()) {
      setErreur("Le titre du poste ne peut pas être vide.");
      return;
    }
    setOccupe(true);
    setErreur(null);
    try {
      onSaved(await renommerOffre(offre.id, { titre: titre.trim(), reference: reference.trim() || null }));
    } catch {
      setErreur("L'enregistrement a échoué. Réessayez.");
      setOccupe(false);
    }
  }

  return (
    <form onSubmit={enregistrer} noValidate className="mt-2 space-y-3 rounded border border-line bg-surface p-3">
      <div className="grid gap-3 sm:grid-cols-[1fr_14rem]">
        <Field id={idTitre} label="Titre du poste">
          <TextInput
            id={idTitre}
            value={titre}
            maxLength={200}
            autoFocus
            onChange={(e) => setTitre(e.target.value)}
            aria-invalid={erreur ? true : undefined}
          />
        </Field>
        <Field id={idRef} label="Référence">
          <TextInput
            id={idRef}
            value={reference}
            maxLength={60}
            className="font-mono"
            placeholder="ORV-LOG-2611"
            onChange={(e) => setReference(e.target.value)}
          />
        </Field>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="primary" size="sm" icon="check" loading={occupe}>
          Enregistrer
        </Button>
        <Button size="sm" variant="ghost" onClick={onCancel} disabled={occupe}>
          Annuler
        </Button>
      </div>
      <InlineFeedback error={erreur} />
    </form>
  );
}
