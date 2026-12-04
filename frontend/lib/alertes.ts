// Regroupement des alertes de la Fiche_Synthèse (logique pure, sans dépendance).
// Les alertes « citation_rejetee » (données du CV écartées) sont regroupées en un seul encart compact ;
// l'injection reste prioritaire et affichée en tête.

import type { Alerte } from "./types";

export interface AlertesRegroupees {
  /** Alertes affichées en tête de fiche : injection d'abord, puis les autres (hors citations rejetées). */
  prioritaires: Alerte[];
  /** Données du CV écartées faute de citation vérifiable (dédoublonnées). */
  ecartees: Alerte[];
}

/** Catégorie lisible extraite de « Citation non vérifiable dans le CV (outil) : donnée écartée. » */
export function categorieEcartee(a: Alerte): string {
  const m = /\(([^)]+)\)/.exec(a.message);
  const cat = (m?.[1] ?? "").trim().toLowerCase();
  const libelles: Record<string, string> = {
    outil: "Outil",
    certification: "Certification",
    langue: "Langue",
    experience: "Expérience",
    formation: "Formation",
    interruption_carriere: "Interruption de carrière",
  };
  return libelles[cat] ?? (cat ? cat.charAt(0).toUpperCase() + cat.slice(1) : "Donnée");
}

export function regrouperAlertes(alertes: Alerte[]): AlertesRegroupees {
  const vues = new Set<string>();
  const ecartees: Alerte[] = [];
  const autres: Alerte[] = [];
  for (const a of alertes) {
    if (a.type === "citation_rejetee") {
      const cle = `${a.message}|${a.extrait ?? ""}`;
      if (!vues.has(cle)) {
        vues.add(cle);
        ecartees.push(a);
      }
    } else {
      autres.push(a);
    }
  }
  const prioritaires = [...autres].sort((a, b) => Number(b.type === "injection") - Number(a.type === "injection"));
  return { prioritaires, ecartees };
}

export function libelleDonneesEcartees(n: number): string {
  return n === 1
    ? "1 donnée du CV n'a pas pu être vérifiée et a été écartée"
    : `${n} données du CV n'ont pas pu être vérifiées et ont été écartées`;
}
