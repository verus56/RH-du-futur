import type {
  CandidatDetail,
  EtatPreEntretien,
  StatutCritere,
  VerdictCode,
} from "@/lib/types";
import type { Tone } from "./ui/Badge";
import type { IconName } from "./ui/Icon";

export const VERDICT_LABEL: Record<VerdictCode, string> = {
  a_rencontrer: "À rencontrer",
  a_examiner: "À examiner",
  non_retenu: "Non retenu",
};

export const STATUT_LABEL: Record<StatutCritere, string> = {
  rempli: "Rempli",
  partiel: "Partiel",
  non_rempli: "Non rempli",
  inconnu: "Inconnu",
};

export const VERDICT_TONE: Record<VerdictCode, Tone> = {
  a_rencontrer: "ok",
  a_examiner: "warn",
  non_retenu: "neutral",
};

export const VERDICT_ICON: Record<VerdictCode, IconName> = {
  a_rencontrer: "check",
  a_examiner: "list",
  non_retenu: "close",
};

export const STATUT_TONE: Record<StatutCritere, Tone> = {
  rempli: "ok",
  partiel: "warn",
  non_rempli: "danger",
  inconnu: "neutral",
};

export const STATUT_ICON: Record<StatutCritere, IconName> = {
  rempli: "check",
  partiel: "alert",
  non_rempli: "close",
  inconnu: "info",
};

export const PRE_ENTRETIEN_LABEL: Record<EtatPreEntretien, string> = {
  non_invite: "Non invité",
  invite: "Lien généré",
  en_cours: "En cours",
  termine: "Terminé",
};

export const PRE_ENTRETIEN_TONE: Record<EtatPreEntretien, Tone> = {
  non_invite: "neutral",
  invite: "info",
  en_cours: "warn",
  termine: "ok",
};

export function dateCourte(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? ""
    : d.toLocaleString("fr-FR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
}

export const MAX_POINTS = 3;

export interface Point {
  texte: string;
  detail?: string;
}

function libelle(c: CandidatDetail, id: string): string {
  return c.criteres[id] ?? "Critère supprimé";
}

/** Points forts : critères remplis (3 max). */
export function pointsForts(c: CandidatDetail): Point[] {
  return c.statuts_criteres
    .filter((s) => s.statut === "rempli")
    .slice(0, MAX_POINTS)
    .map((s) => ({ texte: libelle(c, s.critere_id) }));
}

/**
 * Points de vigilance (3 max), par priorité : alerte d'injection, non rempli, partiel,
 * interruption de carrière (note neutre, 6.3), autres alertes (dont langue, retard), inconnu.
 */
export function pointsVigilance(c: CandidatDetail): Point[] {
  const alertes = c.alertes.filter((a) => a.type !== "pdf_scanne_ou_vide");
  const injection: Point[] = alertes
    .filter((a) => a.type === "injection")
    .map((a) => ({ texte: "Tentative d'injection détectée", detail: a.message }));
  const parStatut = (st: StatutCritere, suffixe: string): Point[] =>
    c.statuts_criteres
      .filter((s) => s.statut === st)
      .map((s) => ({ texte: `${libelle(c, s.critere_id)} : ${suffixe}` }));
  const interruption: Point[] = c.profil_structure?.interruption_carriere
    ? [
        {
          texte: "Interruption de carrière",
          detail:
            "Information neutre, sans effet sur le verdict" +
            (c.profil_structure.interruption_carriere.duree_mois
              ? ` (${c.profil_structure.interruption_carriere.duree_mois} mois)`
              : ""),
        },
      ]
    : [];
  const autres: Point[] = alertes
    .filter((a) => a.type !== "injection")
    .map((a) => ({ texte: a.message }));
  const langues = new Set(
    c.echanges.map((e) => e.langue_detectee).filter((l): l is string => !!l && l !== "fr"),
  );
  const langue: Point[] = langues.size
    ? [{ texte: `Entretien mené en ${Array.from(langues).join(", ")}`, detail: "Note neutre" }]
    : [];
  return [
    ...injection,
    ...parStatut("non_rempli", "non rempli"),
    ...parStatut("partiel", "partiel"),
    ...interruption,
    ...autres,
    ...langue,
    ...parStatut("inconnu", "information absente du CV"),
  ].slice(0, MAX_POINTS);
}

/** Découpe `texte` en [avant, extrait, après] pour la citation (insensible à la casse/espaces). */
export function localiserCitation(
  texte: string,
  citation: string | null,
): { avant: string; extrait: string; apres: string } | null {
  if (!citation) return null;
  const mots = citation.trim().split(/\s+/).filter(Boolean);
  if (mots.length === 0) return null;
  const motif = mots.map((m) => m.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("\\s+");
  const m = new RegExp(motif, "i").exec(texte);
  if (!m) return null;
  return {
    avant: texte.slice(0, m.index),
    extrait: m[0],
    apres: texte.slice(m.index + m[0].length),
  };
}
