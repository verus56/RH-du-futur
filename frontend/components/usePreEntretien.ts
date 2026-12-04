"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, retirerDeSelection, selectionnerPourEntretien } from "@/lib/api";
import { ERREURS, messageErreurKanban } from "@/lib/kanbanTexts";
import type { CandidatDetail, PreEntretien as EtatPre } from "@/lib/types";

export interface LienPreEntretien {
  url: string;
  expire_le: string | null;
}

/** État du pré-entretien : champ Kanban du détail, sinon déduit de l'état historique. */
export function etatPre(c: CandidatDetail): EtatPre {
  if (c.pre_entretien) return c.pre_entretien;
  if (c.etat_pre_entretien === "termine") return "cloture";
  if (c.etat_pre_entretien === "en_cours") return "en_cours";
  return "non_commence";
}

/**
 * Pré-entretien candidat depuis la fiche : le lien (`lien_pre_entretien`, chemin relatif) n'existe qu'une
 * fois le candidat sélectionné pour un entretien. La sélection est l'unique façon de le générer ;
 * « Retirer de la sélection » suit les mêmes règles que la carte du tableau.
 */
export function usePreEntretien(candidat: CandidatDetail | null, onChanged?: () => void) {
  const [copie, setCopie] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  const [occupe, setOccupe] = useState(false);
  const [confirmation, setConfirmation] = useState(false);
  const minuteur = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(
    () => () => {
      if (minuteur.current) clearTimeout(minuteur.current);
    },
    [],
  );

  const chemin = candidat?.lien_pre_entretien ?? null;
  const expireLe = candidat?.lien_expire_le ?? null;
  const etat: EtatPre = candidat ? etatPre(candidat) : "non_commence";
  const lien: LienPreEntretien | null =
    chemin && typeof window !== "undefined"
      ? { url: `${window.location.origin}${chemin}`, expire_le: expireLe }
      : null;
  const url = lien?.url;
  const id = candidat?.id;

  const copier = useCallback(async () => {
    if (!url) return;
    setErreur(null);
    try {
      await navigator.clipboard.writeText(url);
      setCopie(true);
      if (minuteur.current) clearTimeout(minuteur.current);
      minuteur.current = setTimeout(() => setCopie(false), 2000);
    } catch {
      setErreur(ERREURS.copie + " Sélectionnez le lien et copiez-le manuellement.");
    }
  }, [url]);

  const agir = useCallback(
    async (action: () => Promise<unknown>) => {
      setOccupe(true);
      setErreur(null);
      try {
        await action();
        setConfirmation(false);
        onChanged?.();
      } catch (e) {
        setErreur(e instanceof ApiError ? messageErreurKanban(e.code, e.message) : ERREURS.action);
      } finally {
        setOccupe(false);
      }
    },
    [onChanged],
  );

  const selectionner = useCallback(() => {
    if (id) void agir(() => selectionnerPourEntretien(id));
  }, [id, agir]);

  const retirer = useCallback(() => {
    if (!id) return;
    if (etat === "en_cours" && !confirmation) {
      setConfirmation(true);
      return;
    }
    void agir(() => retirerDeSelection(id, etat === "en_cours"));
  }, [id, etat, confirmation, agir]);

  return {
    etat,
    lien,
    copie,
    erreur,
    occupe,
    confirmation,
    copier,
    selectionner,
    retirer,
    annulerConfirmation: () => setConfirmation(false),
  };
}

export type PreEntretien = ReturnType<typeof usePreEntretien>;
