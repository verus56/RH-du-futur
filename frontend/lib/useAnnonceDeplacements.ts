"use client";

import { useEffect, useRef, useState } from "react";
import { COLONNES, nomAffichage } from "./kanbanTexts";
import type { CandidatResume } from "./types";

/** Phrases d'annonce pour les candidats dont la colonne a changé entre deux listes. */
export function diffDeplacements(avant: CandidatResume[], apres: CandidatResume[]): string[] {
  const colonnesAvant = new Map(avant.map((c) => [c.id, c.colonne ?? "tri"]));
  const phrases: string[] = [];
  for (const c of apres) {
    const col = c.colonne ?? "tri";
    const ancienne = colonnesAvant.get(c.id);
    if (ancienne !== undefined && ancienne !== col) {
      phrases.push(`${nomAffichage(c)} déplacé vers ${COLONNES[col]}`);
    }
  }
  return phrases;
}

/**
 * Compare la liste précédente et la nouvelle (par identifiant et colonne) et renvoie le texte
 * à placer dans la région à annonce polie. Vide tant qu'aucun déplacement n'a eu lieu.
 */
export function useAnnonceDeplacements(candidats: CandidatResume[]): string {
  const precedent = useRef<CandidatResume[] | null>(null);
  const [annonce, setAnnonce] = useState("");
  useEffect(() => {
    const avant = precedent.current;
    precedent.current = candidats;
    if (!avant) return;
    const phrases = diffDeplacements(avant, candidats);
    if (phrases.length > 0) setAnnonce(phrases.join(". "));
  }, [candidats]);
  return annonce;
}
