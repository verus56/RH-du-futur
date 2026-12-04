// Présentation des limites de l'évaluation finale (logique pure, sans dépendance).
// Les avertissements techniques de la validation (éléments écartés) sont regroupés sur une seule ligne
// avec le détail replié ; les limites rédigées par l'IA restent des puces.

interface ContenuLimites {
  limites: string[];
  avertissements?: string[];
  nb_elements_ecartes?: number;
}

export interface LimitesAffichees {
  /** Limites de contenu (rédigées par l'IA) : puces. */
  limites: string[];
  /** Nombre d'éléments écartés (0 : rien à signaler). */
  nbEcartes: number;
  /** Détails techniques dédoublonnés (replié par défaut). */
  details: string[];
}

// Anciennes évaluations : les avertissements de validation étaient mêlés aux limites.
const MOTIFS_VALIDATION: RegExp[] = [
  /^Un point fort a été retiré/,
  /^Une analyse en double/,
  /^Une analyse portant sur une question inconnue/,
  /^Aucune analyse pour la question/,
  /^La citation de l'analyse/,
  /^Le résumé de la question/,
  /^Une vigilance \(question/,
  /^Une citation \(question/,
  /^Une compétence manquante/,
  /^La recommandation ne référençait/,
  /^L'argumentaire contenait/,
  /^Une limite contenait/,
  /^Score global (?:invalide|hors bornes)/,
];

/** Remplace les identifiants internes restant dans d'anciennes évaluations (perso_1, disponibilite...). */
export function libelleSansIdentifiant(texte: string): string {
  const fixes: Record<string, string> = {
    disponibilite: "la disponibilité",
    mobilite: "la mobilité",
    pretentions_salariales: "les prétentions salariales",
    permis_conduire: "le permis de conduire",
    horaires_decales: "les horaires décalés",
    niveau_anglais: "le niveau d'anglais",
  };
  return texte
    .replace(/\b(question\s+)?perso_(\d+)\b/gi, (_m, q: string | undefined, n: string) =>
      `${q ? "" : "la "}question personnalisée ${n}`,
    )
    .replace(/\b(question\s+)?(disponibilite|mobilite|pretentions_salariales|permis_conduire|horaires_decales|niveau_anglais)\b/gi,
      (_m, q: string | undefined, id: string) => `${q ? "question sur " : "la question sur "}${fixes[id.toLowerCase()]}`,
    );
}

function dedoublonner(lignes: string[]): string[] {
  const comptes = new Map<string, number>();
  for (const l of lignes) comptes.set(l, (comptes.get(l) ?? 0) + 1);
  return [...comptes].map(([l, n]) => (n > 1 ? `${l} (×${n})` : l));
}

export function limitesAffichees(c: ContenuLimites): LimitesAffichees {
  const avert = c.avertissements ?? [];
  const propres: string[] = [];
  const heritees: string[] = [];
  for (const l of c.limites) {
    (MOTIFS_VALIDATION.some((re) => re.test(l)) ? heritees : propres).push(l);
  }
  const details = dedoublonner([...avert.map(libelleSansIdentifiant), ...heritees.map(libelleSansIdentifiant)]);
  const nbEcartes = (c.nb_elements_ecartes ?? avert.length) + heritees.length;
  return {
    limites: [...new Set(propres.map(libelleSansIdentifiant))],
    nbEcartes: details.length ? nbEcartes : 0,
    details,
  };
}

export function libelleEcartes(n: number): string {
  return n === 1
    ? "1 élément non vérifiable a été écarté"
    : `${n} éléments non vérifiables ont été écartés`;
}
