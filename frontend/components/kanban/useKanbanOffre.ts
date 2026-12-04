"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ApiError,
  annulerDecision,
  getOffre,
  listerCandidatsKanban,
  relancerEvaluation,
  retirerDeSelection,
  selectionnerPourEntretien,
} from "@/lib/api";
import { ERREURS, messageErreurKanban } from "@/lib/kanbanTexts";
import type { CandidatResume, ListeCandidats, OffreDetail } from "@/lib/types";

/** Intervalle maximal entre deux lectures (exigence 26.5). */
export const INTERVALLE_REPOS_MS = 10_000;
/** Intervalle pendant une analyse de CV ou une évaluation en cours. */
export const INTERVALLE_ACTIF_MS = 3_000;
export const MSG_ACTUALISATION = "Actualisation impossible, nouvelle tentative en cours";

/** Vrai si un CV ou une évaluation est en cours de traitement. */
export function traitementEnCours(candidats: CandidatResume[]): boolean {
  return candidats.some((c) => c.etat_traitement === "en_cours" || c.statut_evaluation === "en_cours");
}

export function intervalleSuivant(candidats: CandidatResume[]): number {
  return traitementEnCours(candidats) ? INTERVALLE_ACTIF_MS : INTERVALLE_REPOS_MS;
}

function messageAction(e: unknown): string {
  return e instanceof ApiError ? messageErreurKanban(e.code, e.message) : ERREURS.action;
}

function ajouter(s: ReadonlySet<string>, id: string): Set<string> {
  return new Set(s).add(id);
}
function retirer(s: ReadonlySet<string>, id: string): Set<string> {
  const n = new Set(s);
  n.delete(id);
  return n;
}

/**
 * Données du tableau d'une offre : lecture périodique sans rechargement (3 s pendant un traitement,
 * 10 s au plus sinon), pause onglet masqué, conservation de l'affichage en cas d'échec, et
 * actions Kanban avec indicateurs d'occupation par candidat.
 */
export function useKanbanOffre(offreId: string) {
  const [offre, setOffre] = useState<OffreDetail | null>(null);
  const [liste, setListe] = useState<ListeCandidats | null>(null);
  const [actualisationEchec, setActualisationEchec] = useState(false);
  const [introuvable, setIntrouvable] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  const [occupes, setOccupes] = useState<ReadonlySet<string>>(new Set());
  const [relances, setRelances] = useState<ReadonlySet<string>>(new Set());

  const minuteur = useRef<ReturnType<typeof setTimeout> | null>(null);
  const actif = useRef(true);
  const enVol = useRef(false);
  const sequence = useRef(0); // invalide les lectures plus anciennes qu'une mise à jour optimiste
  const refaire = useRef(false);

  const planifier = useCallback((delai: number, charger: () => void) => {
    if (minuteur.current) clearTimeout(minuteur.current);
    minuteur.current = null;
    // Onglet masqué : pas de lecture ; la reprise se fait au retour de visibilité.
    if (!actif.current || document.visibilityState === "hidden") return;
    minuteur.current = setTimeout(charger, delai);
  }, []);

  const chargerRef = useRef<() => Promise<void>>(async () => {});
  const charger = useCallback(async () => {
    if (enVol.current) {
      refaire.current = true; // une lecture est déjà en cours : en refaire une dès qu'elle se termine
      return;
    }
    enVol.current = true;
    const seq = sequence.current;
    try {
      const res = await listerCandidatsKanban(offreId);
      if (!actif.current) return;
      if (seq === sequence.current) {
        setListe(res);
      }
      setActualisationEchec(false);
      planifier(intervalleSuivant(res.candidats), () => void chargerRef.current());
    } catch (e) {
      if (!actif.current) return;
      if (e instanceof ApiError && e.status === 404) {
        setIntrouvable(true);
        return;
      }
      setActualisationEchec(true);
      planifier(INTERVALLE_ACTIF_MS, () => void chargerRef.current());
    } finally {
      enVol.current = false;
      if (refaire.current && actif.current) {
        refaire.current = false;
        void chargerRef.current();
      }
    }
  }, [offreId, planifier]);
  chargerRef.current = charger;

  useEffect(() => {
    actif.current = true;
    getOffre(offreId)
      .then((o) => actif.current && setOffre(o))
      .catch((e) => {
        if (actif.current && e instanceof ApiError && e.status === 404) setIntrouvable(true);
      });
    void charger();
    const auChangement = () => {
      if (document.visibilityState === "visible") void chargerRef.current();
      else if (minuteur.current) {
        clearTimeout(minuteur.current);
        minuteur.current = null;
      }
    };
    document.addEventListener("visibilitychange", auChangement);
    return () => {
      document.removeEventListener("visibilitychange", auChangement);
      actif.current = false;
      if (minuteur.current) clearTimeout(minuteur.current);
    };
  }, [offreId, charger]);

  /** Lecture immédiate (après une action, un dépôt de CV ou une décision). */
  const rafraichir = useCallback(() => {
    if (minuteur.current) clearTimeout(minuteur.current);
    void chargerRef.current();
  }, []);

  /** Exécute une action sur un candidat : occupation, erreur lisible, puis lecture immédiate. */
  const agir = useCallback(
    async (id: string, action: () => Promise<unknown>, optimiste?: (c: CandidatResume) => CandidatResume) => {
      setErreur(null);
      setOccupes((s) => ajouter(s, id));
      try {
        await action();
        if (optimiste) {
          sequence.current += 1;
          setListe((l) =>
            l ? { ...l, candidats: l.candidats.map((c) => (c.id === id ? optimiste(c) : c)) } : l,
          );
        }
      } catch (e) {
        setErreur(messageAction(e));
      } finally {
        if (actif.current) setOccupes((s) => retirer(s, id));
        if (actif.current) rafraichir();
      }
    },
    [rafraichir],
  );

  const selectionner = useCallback(
    (c: CandidatResume) =>
      agir(c.id, () => selectionnerPourEntretien(c.id), (x) => ({
        ...x,
        colonne: "entretien",
        sous_groupe: null,
        selection_entretien_le: new Date().toISOString(),
      })),
    [agir],
  );

  const retirerSelection = useCallback(
    (c: CandidatResume, confirme?: boolean) =>
      agir(c.id, () => retirerDeSelection(c.id, Boolean(confirme)), (x) => ({
        ...x,
        colonne: "tri",
        sous_groupe: x.groupe ?? "sans_verdict",
        lien_pre_entretien: null,
      })),
    [agir],
  );

  const annuler = useCallback((c: CandidatResume) => agir(c.id, () => annulerDecision(c.id)), [agir]);

  const relancer = useCallback(
    async (c: CandidatResume) => {
      setErreur(null);
      setRelances((s) => ajouter(s, c.id));
      try {
        await relancerEvaluation(c.id);
      } catch (e) {
        setErreur(e instanceof ApiError && e.status === 409 ? ERREURS.evaluationNonCloturee : messageAction(e));
      } finally {
        if (actif.current) {
          setRelances((s) => retirer(s, c.id));
          rafraichir();
        }
      }
    },
    [rafraichir],
  );

  const actions = useMemo(
    () => ({ selectionner, retirerSelection, annuler, relancer }),
    [selectionner, retirerSelection, annuler, relancer],
  );

  return {
    offre,
    setOffre,
    liste,
    candidats: liste?.candidats ?? [],
    actualisationEchec,
    introuvable,
    erreur,
    setErreur,
    occupes,
    relances,
    rafraichir,
    actions,
  };
}
