// Dictionnaire de textes français du Tableau Kanban (exigences 21, 26.9, 20.9).
// Aucune mention de fournisseur d'IA : on parle de « service IA ».

import type {
  Colonne,
  NiveauConfiance,
  PreEntretien,
  RecommandationValeur,
  StatutEvaluation,
  VerdictCode,
} from "./types";

export const COLONNES: Record<Colonne, string> = {
  tri: "Tri des CV",
  entretien: "Entretien à réaliser",
  decision: "Évaluation et décision finale",
};

/** Sous-groupes de la colonne « Tri des CV » (ordre d'affichage). */
export const SOUS_GROUPES_TRI: Record<string, string> = {
  a_rencontrer: "À rencontrer",
  a_examiner: "À examiner",
  non_retenu: "Non retenu",
  sans_verdict: "En cours d'analyse",
};

/** Sous-groupes de la colonne « Évaluation et décision finale ». */
export const SOUS_GROUPES_DECISION: Record<string, string> = {
  sans_decision: "À décider",
  acceptes: "Acceptés",
  refuses: "Refusés",
};

const titre = (m: string) =>
  m.replace(/[^\-'’]+/g, (p) => p.charAt(0).toUpperCase() + p.slice(1).toLowerCase());

/**
 * Nettoie un nom de fichier (ou un nom qui en contient la trace) : sans extension, sans underscores,
 * sans préfixe « CV 01 - » / « cv01_ » ni suffixe « -dcv », en casse de titre si tout en minuscules
 * ou tout en majuscules. Ne retourne jamais « xxx.docx ».
 */
export function nettoyerNomFichier(brut?: string | null): string {
  if (!brut || !brut.trim()) return "";
  let s = brut.trim().replace(/\.(?:docx?|pdf|odt|rtf|txt)$/i, "").replace(/_/g, " ");
  const sansPrefixe = s
    .replace(/^\s*(?:cv|curriculum(?:\s+vitae)?|resume|résumé)(?=[\s_.:\d-])[\s_.-]*\d*[\s_.:-]*/i, "")
    .replace(/^[\s\-_.]+|[\s\-_.]+$/g, "");
  const sansSuffixe = sansPrefixe.replace(/[\s_.-]+(?:d?cv|resume|résumé)$/i, "").replace(/^[\s\-_.]+|[\s\-_.]+$/g, "");
  s = sansSuffixe || sansPrefixe || s.trim();
  s = s.replace(/([a-zà-ÿ])([A-ZÀ-Þ])/g, "$1 $2").replace(/\s+/g, " ").trim();
  if (s && (s === s.toLowerCase() || s === s.toUpperCase())) {
    s = s.split(" ").map(titre).join(" ");
  }
  return s;
}

/** Nom à afficher au recruteur : nom lu dans le CV, sinon nom de fichier nettoyé (jamais le nom brut). */
export function nomAffichage(
  c: { nom?: string | null; nom_affiche?: string | null; nom_fichier?: string | null },
  repli: string = "Candidat sans nom",
): string {
  const propre = (v?: string | null) => {
    const s = nettoyerNomFichier(v);
    return s || null;
  };
  // « nom » (ou un ancien serveur) peut contenir le nom de fichier brut : toujours nettoyé.
  return propre(c.nom_affiche) || propre(c.nom) || propre(c.nom_fichier) || repli;
}

/**
 * Verdicts dont le motif est rendu en rouge (jeton `danger`, 7,2:1 sur la carte). Pour étendre le rouge
 * à tous les verdicts, remplacer par ["a_rencontrer", "a_examiner", "non_retenu"] : une seule ligne.
 * « À rencontrer » reste à l'encre : un « tous les critères sont remplis » rouge passerait pour une erreur.
 */
export const MOTIF_ROUGE_POUR: readonly VerdictCode[] = ["a_examiner", "non_retenu"];

/** Classe de couleur du texte du motif selon le verdict (le libellé « Motif : » reste toujours présent). */
export function classeMotif(verdict: VerdictCode | null | undefined, normale = "text-ink"): string {
  return verdict && MOTIF_ROUGE_POUR.includes(verdict) ? "text-danger" : normale;
}

/** Filtre de la colonne « Tri des CV ». */
export const FILTRE_TRI = {
  titre: "Filtrer par verdict suggéré",
  libelles: {
    tous: "Tous",
    a_rencontrer: "À rencontrer (validés)",
    a_examiner: "À examiner",
    non_retenu: "Non retenus (rejetés)",
  },
} as const;

/** « 3 candidats affichés » (texte visible et annonce polie). */
export function formaterAffiches(n: number): string {
  return `${n} candidat${n > 1 ? "s" : ""} affiché${n > 1 ? "s" : ""}`;
}

export const ACTIONS = {
  selectionner: "Sélectionner pour entretien",
  refuser: "Refuser",
  accepter: "Accepter",
  retirer: "Retirer de la sélection",
  copierLien: "Copier le lien",
  lienCopie: "Lien copié",
  relancerEvaluation: "Relancer l'évaluation",
  annulerDecision: "Annuler la décision",
  confirmer: "Confirmer",
  annuler: "Annuler",
  voirFiche: "Voir la fiche",
} as const;

/** Mail d'invitation au pré-entretien (brouillon créé à la sélection, envoi simulé après relecture). */
export const MAIL_INVITATION = {
  titre: "Mail d'invitation au pré-entretien",
  aide: "Relisez le mail. Il contient le lien personnel du candidat. Rien n'est envoyé tant que vous ne confirmez pas.",
  brouillon: "Brouillon",
  envoyeBadge: "Envoyé (simulé)",
  enregistrer: "Enregistrer le texte",
  envoyer: "Envoyer le mail (simulé)",
  envoye: (date: string) => (date ? `Mail envoyé (simulé) le ${date}` : "Mail envoyé (simulé)"),
  erreurReseau: "Impossible d'envoyer le mail. Vérifiez votre connexion et réessayez.",
} as const;

export const PRE_ENTRETIEN: Record<PreEntretien, string> = {
  non_commence: "Non commencé",
  en_cours: "En cours",
  cloture: "Clôturé",
};

export const STATUT_EVALUATION: Record<StatutEvaluation, string> = {
  en_cours: "Évaluation en cours",
  termine: "Évaluation terminée",
  echec: "Évaluation en échec",
  non_applicable: "Évaluation non applicable",
};

export const CONFIANCE: Record<NiveauConfiance, string> = {
  faible: "Confiance faible",
  moyen: "Confiance moyenne",
  eleve: "Confiance élevée",
};

export const RECOMMANDATION: Record<RecommandationValeur, string> = {
  accepter: "Accepter",
  refuser: "Refuser",
  approfondir: "Approfondir",
};

export const MENTIONS = {
  aideDecision: "Évaluation IA : aide à la décision, la décision appartient au recruteur",
  scoreDistinctVerdict: "Le score est distinct du verdict de tri des CV.",
} as const;

/** Textes propres aux cartes candidat (tâche 23.3). */
export const CARTES = {
  suggestionMoteur: "suggestion du moteur de règles",
  evaluationIa: "Évaluation IA (aide à la décision)",
  sansNom: "Candidat sans nom",
  analyseEnCours: "Analyse en cours",
  aTraiterManuellement: "À traiter manuellement",
  erreurTraitement: "Erreur de traitement",
  alerte: (n: number) => `${n} alerte${n > 1 ? "s" : ""}`,
  reponseEnRetard: "Réponse en retard",
  invitationLe: "Invité le",
  lienExpireLe: "Lien expire le",
  lienExpire: "Lien expiré",
  lienIndisponible: "Lien indisponible",
  selectionneLe: "Sélectionné le",
  score: "Score",
  confiance: "Confiance",
  recommandation: "Recommandation",
  evaluationIndisponible: "Évaluation indisponible",
  limitesConfianceFaible:
    "Confiance faible : le score est indicatif. Relisez la fiche (réponses et citations) avant de décider.",
  decision: "Décision",
  decisionLe: "le",
  message: "Message",
  messageBrouillon: "brouillon",
  messageEnvoye: "envoyé (simulé)",
  accepte: "Accepté",
  refuse: "Refusé",
} as const;

export const ETATS_VIDES: Record<Colonne, string> = {
  tri: "Aucun CV à trier. Déposez des CV pour alimenter cette colonne.",
  entretien: "Aucun candidat sélectionné pour un entretien.",
  decision: "Aucun entretien clôturé en attente de décision.",
};

export const ETAT_VIDE_SOUS_GROUPE = "Aucun candidat dans ce groupe.";

export const CONFIRMATIONS = {
  retirerEntretienCommence:
    "L'entretien de ce candidat est déjà commencé. Le retirer de la sélection révoque son lien. Confirmer ?",
} as const;

export const ERREURS = {
  transition_interdite: "Cette action n'est pas possible dans l'état actuel du candidat.",
  confirmation_requise: "Confirmation requise : l'entretien est déjà commencé.",
  evaluationNonCloturee: "L'évaluation ne peut être relancée qu'après la clôture de l'entretien.",
  chargement: "Impossible de charger le tableau. Réessayez.",
  action: "L'action a échoué. Réessayez.",
  copie: "Impossible de copier le lien.",
  evaluationEchec: "L'évaluation a échoué. Vous pouvez la relancer.",
} as const;

/** Message d'erreur pour une erreur d'API Kanban (code 409) ; repli sur le message serveur. */
export function messageErreurKanban(code: string | undefined, messageServeur?: string): string {
  if (code === "transition_interdite") return ERREURS.transition_interdite;
  if (code === "confirmation_requise") return ERREURS.confirmation_requise;
  return messageServeur || ERREURS.action;
}
