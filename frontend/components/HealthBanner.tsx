"use client";

import { useEffect, useState } from "react";
import { getHealth } from "@/lib/api";
import Icon from "./ui/Icon";

// Nom de la variable d'environnement à renseigner côté Backend. /api/health ne renvoie
// qu'un booléen (mistral_api_key_present) : ce littéral est donc le seul endroit du
// Frontend où ce nom apparaît. Aucune valeur de clé n'est jamais manipulée ici.
const MISSING_VAR_NAME = "MISTRAL_API_KEY";
export { MISSING_VAR_NAME }; // réutilisé par EvaluationPanel (message « Évaluation indisponible »)

export default function HealthBanner() {
  const [keyPresent, setKeyPresent] = useState<boolean | null>(null);

  useEffect(() => {
    let annule = false;
    getHealth()
      .then((h) => {
        if (!annule) setKeyPresent(h.mistral_api_key_present);
      })
      .catch(() => {
        if (!annule) setKeyPresent(null);
      });
    return () => {
      annule = true;
    };
  }, []);

  if (keyPresent !== false) return null;
  return (
    <div role="alert" className="border-b-2 border-ink bg-signal text-ink">
      <p className="mx-auto flex max-w-page items-start gap-2 px-4 py-2 text-small lg:px-8">
        <Icon name="alert" size={18} className="mt-0.5" />
        <span>
          <strong className="font-semibold">Mode dégradé.</strong> La variable{" "}
          <code className="rounded-sm bg-ink px-1.5 py-0.5 font-medium text-ink-inverse">{MISSING_VAR_NAME}</code>{" "}
          n&apos;est pas renseignée : les fonctions qui dépendent de l&apos;IA sont indisponibles.
        </span>
      </p>
    </div>
  );
}
