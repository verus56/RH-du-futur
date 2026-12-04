// Types alignés sur backend/app/models/{enums,schemas,tables}.py (UUID et dates en chaînes JSON).

export type NiveauCritere = "eliminatoire" | "important" | "apprecie";
export type StatutCritere = "rempli" | "partiel" | "non_rempli" | "inconnu";
export type CodeCritere =
  | "management"
  | "wms"
  | "securite"
  | "anglais"
  | "francais"
  | "disponibilite"
  | "formation"
  | "autre";

export type VerdictCode = "a_rencontrer" | "a_examiner" | "non_retenu";
export type StatutTraitement = "en_cours" | "ok" | "a_traiter_manuellement";
export type EtatTraitement = "en_cours" | "termine" | "a_traiter_manuellement" | "erreur";
export type InputMode = "voice" | "text";
export type StatutMessage = "brouillon" | "en_attente" | "envoyé (simulé)";

export interface Offre {
  id: string;
  texte_annonce: string;
  titre: string | null;
  /** Référence de l'annonce (ex. ORV-LOG-2611), si connue. */
  reference?: string | null;
  cree_le: string;
  criteres_valides: boolean;
  criteres_valides_le: string | null;
}

export interface Critere {
  id: string;
  libelle: string;
  niveau: NiveauCritere;
  description: string;
  code: CodeCritere | null;
}

/** Offre avec ses critères (POST/GET /api/offres/{id}, PUT /criteres). */
export interface OffreDetail extends Offre {
  criteres: Critere[];
}

/** Réponse de POST /api/offres/extraction-texte : texte brut d'une annonce PDF ou DOCX. */
export interface TexteExtrait {
  texte: string;
  tronque: boolean;
}

/** Élément de GET /api/offres. */
export interface OffreResume {
  id: string;
  titre: string | null;
  reference?: string | null;
  cree_le: string;
  criteres_valides: boolean;
  nb_criteres: number;
}

/** Critère en cours d'édition (pas encore enregistré). */
export interface CritereBrouillon {
  libelle: string;
  niveau: NiveauCritere;
  description: string;
  code?: CodeCritere | null;
}

export interface ItemAvecCitation {
  valeur: string;
  citation: string;
}

export interface InterruptionCarriere {
  duree_mois: number | null;
  citation: string;
}

export interface ExperienceProfil {
  poste: string;
  duree_mois: number;
  taille_equipe: number | null;
  est_encadrement_hierarchique: boolean;
  citation: string;
}

export interface ProfilStructure {
  experiences: ExperienceProfil[];
  outils: ItemAvecCitation[];
  langues: ItemAvecCitation[];
  certifications: ItemAvecCitation[];
  formation: ItemAvecCitation | null;
  interruption_carriere: InterruptionCarriere | null;
}

export interface StatutCritereResultat {
  critere_id: string;
  statut: StatutCritere;
  source: "calcule" | "llm";
  citation: string | null;
  explication: string | null;
}

export interface VerdictResult {
  verdict: VerdictCode;
  motif_principal: string;
  regles_appliquees: string[];
  calcule_le: string;
}

export interface Alerte {
  type: string;
  message: string;
  extrait: string | null;
  horodatage: string;
}

export interface ReponseStructuree {
  question_id: string;
  type: "fixe" | "personnalisee";
  valeur: string | number | boolean | null;
  champ_type: "texte" | "fourchette_salariale" | "booleen" | "niveau_cecrl" | "non_precisee";
  citation: string;
  input_mode: InputMode;
}

export interface EchangeEntretien {
  id: string;
  candidat_id: string;
  question_id: string;
  transcript: string;
  input_mode: InputMode;
  langue_detectee: string | null;
  horodatage: string;
}

export interface Candidat {
  id: string;
  offre_id: string;
  texte_original: string;
  texte_anonymise: string;
  statut_traitement: StatutTraitement;
  etat_traitement: EtatTraitement;
  nom_fichier: string | null;
  traite_le: string | null;
  profil_structure: ProfilStructure | null;
  statuts_criteres: StatutCritereResultat[];
  verdict: VerdictResult | null;
  alertes: Alerte[];
  token_entretien: string | null;
  token_expire_le: string | null;
  voice_consent: boolean | null;
  langue_entretien: "fr" | "en" | null;
}

export interface MessageCandidat {
  id: string;
  candidat_id: string;
  contenu: string;
  statut: StatutMessage;
  date_envoi: string | null;
}

export interface HealthStatus {
  status: string;
  mistral_api_key_present: boolean;
}

// --- Tableau de bord (backend/app/routes/candidats.py) ---
export type EtatPreEntretien = "non_invite" | "invite" | "en_cours" | "termine";

// --- Tableau Kanban (tâche 23.1 ; backend/app/routes/candidats.py et kanban_actions.py) ---
export type Colonne = "tri" | "entretien" | "decision";
/** Tri : a_rencontrer | a_examiner | non_retenu | sans_verdict ; décision : acceptes | refuses | sans_decision ; entretien : null. */
export type SousGroupe =
  | "a_rencontrer"
  | "a_examiner"
  | "non_retenu"
  | "sans_verdict"
  | "acceptes"
  | "refuses"
  | "sans_decision";
export type PreEntretien = "non_commence" | "en_cours" | "cloture";
export type StatutEvaluation = "en_cours" | "termine" | "echec" | "non_applicable";
export type NiveauConfiance = "faible" | "moyen" | "eleve";
export type RecommandationValeur = "accepter" | "refuser" | "approfondir";
export type TypeDecisionFinale = "accepter" | "refuser";
export type CodeErreurKanban = "transition_interdite" | "confirmation_requise";

export interface ChampsKanban {
  colonne: Colonne;
  sous_groupe: string | null;
  selection_entretien_le: string | null;
  invitation_le: string | null;
  lien_expire_le: string | null;
  /** Chemin « /entretien/{jeton} » (colonne Entretien uniquement). */
  lien_pre_entretien: string | null;
  pre_entretien: PreEntretien;
  statut_evaluation: StatutEvaluation | null;
  score_global: number | null;
  niveau_confiance: NiveauConfiance | null;
  recommandation: RecommandationValeur | null;
  decision_finale: TypeDecisionFinale | null;
  decision_finale_le: string | null;
  decision_finale_message_statut: "en_attente" | "envoyé (simulé)" | null;
}

export interface PointFort {
  texte: string;
  source: "cv" | "entretien";
  citation: string;
}

export interface CompetenceManquante {
  critere_id: string;
  critere_libelle: string;
  explication: string;
}

export interface AnalyseReponse {
  question_id: string;
  question: string;
  resume: string;
  adequation: "adequate" | "partielle" | "insuffisante" | "non_precisee";
  vigilance: string | null;
  citation: string | null;
}

export interface ReferenceElement {
  type: "point_fort" | "competence_manquante" | "analyse_reponse";
  index: number;
}

export interface Recommandation {
  valeur: RecommandationValeur;
  argumentaire: string;
  references: ReferenceElement[];
}

/** Contenu de l'évaluation finale (aide à la décision, distinct du Verdict). */
export interface EvaluationContenu {
  score_global: number;
  niveau_confiance: NiveauConfiance;
  points_forts: PointFort[];
  competences_manquantes: CompetenceManquante[];
  analyse_reponses: AnalyseReponse[];
  recommandation: Recommandation;
  limites: string[];
  /** Éléments écartés par la validation (dédoublonnés, « (×n) » si répétés) ; absent des anciennes évaluations. */
  avertissements?: string[];
  nb_elements_ecartes?: number;
}

/** Réponse des routes de transition Kanban (kanban_actions.py::TransitionSortie). */
export interface TransitionKanban {
  colonne: Colonne;
  sous_groupe: string | null;
  selection_entretien_le: string | null;
  decision_finale: TypeDecisionFinale | null;
  chemin_lien: string | null;
  lien_expire_le: string | null;
  message: MessageSortie | null;
}

export interface CandidatResume extends Partial<ChampsKanban> {
  id: string;
  /** Nom à afficher : nom lu dans le CV, sinon nom de fichier nettoyé. */
  nom?: string | null;
  nom_affiche?: string | null;
  nom_fichier: string | null;
  depose_le: string;
  etat_traitement: EtatTraitement;
  verdict: VerdictCode | null;
  groupe: VerdictCode | null;
  motif_principal: string | null;
  etat_pre_entretien: EtatPreEntretien;
  nb_alertes: number;
  reponse_en_retard: boolean;
}

export interface ListeCandidats {
  candidats: CandidatResume[];
  total: number;
  compteurs: Record<string, number>;
  /** Totaux par colonne, hors filtres. */
  compteurs_colonnes?: Record<string, number>;
  /** Totaux par sous-groupe, clé « colonne.sous_groupe ». */
  compteurs_sous_groupes?: Record<string, number>;
}

export interface FichierAccepte {
  nom_fichier: string;
  candidat_id: string;
  etat_traitement: EtatTraitement;
}

export interface FichierRejete {
  nom_fichier: string;
  code: "type_non_supporte" | "trop_volumineux" | "corrompu";
  message: string;
}

export interface UploadResultat {
  acceptes: FichierAccepte[];
  rejetes: FichierRejete[];
}

// --- Fiche de synthèse (GET /api/candidats/{id}, backend/app/routes/candidats.py::CandidatDetail) ---

export interface EchangeSortie {
  question_id: string;
  transcript: string;
  input_mode: InputMode;
  langue_detectee: string | null;
  horodatage: string;
}

export interface MessageSortie {
  id: string;
  contenu: string;
  statut: StatutMessage;
  date_envoi: string | null;
  /** "accepter" | "refuser" | "inviter" (mail d'invitation) ; null pour un message ordinaire. */
  type_decision?: "accepter" | "refuser" | "inviter" | null;
}

export interface CandidatDetail extends Partial<ChampsKanban> {
  id: string;
  /** Messages du candidat (refus, acceptation, invitation au pré-entretien). */
  messages?: MessageSortie[];
  nom?: string | null;
  nom_affiche?: string | null;
  nom_fichier: string | null;
  depose_le: string;
  etat_traitement: EtatTraitement;
  verdict: VerdictCode | null;
  groupe: VerdictCode | null;
  motif_principal: string | null;
  etat_pre_entretien: EtatPreEntretien;
  nb_alertes: number;
  reponse_en_retard: boolean;
  offre_id: string;
  traite_le: string | null;
  regles_appliquees: string[];
  verdict_calcule_le: string | null;
  profil_structure: ProfilStructure | null;
  statuts_criteres: StatutCritereResultat[];
  criteres: Record<string, string>;
  alertes: Alerte[];
  texte_original: string;
  texte_anonymise: string;
  echanges: EchangeSortie[];
  /** Réponses typées du pré-entretien (disponibilité, mobilité, salaire, permis, horaires, anglais). */
  reponses_structurees?: ReponseStructuree[];
  /** Contenu complet de l'évaluation finale, si elle existe. */
  evaluation?: EvaluationContenu | null;
  /** Métadonnées de l'évaluation (additives) : modèle, date de calcul, motif d'échec, version précédente. */
  evaluation_modele?: string | null;
  evaluation_calculee_le?: string | null;
  evaluation_motif_echec?: string | null;
  evaluation_version_precedente?: EvaluationContenu | null;
}

// --- Pré-entretien candidat (tâche 9.5) ---
export type LangueEntretien = "fr" | "en";

export interface QuestionEntretien {
  id: string;
  type: "fixe" | "personnalisee";
  texte: string;
  index: number;
}

export interface EtatEntretien {
  langue: LangueEntretien;
  clos: boolean;
  question: QuestionEntretien | null;
  nb_echanges: number;
  mode_vocal_disponible: boolean;
  voice_consent: boolean | null;
  message_cloture?: string | null;
  /** Message final (invitation ou refus) une fois validé par le recruteur ; texte uniquement. */
  message_final?: string | null;
  /** Échanges passés (reprise) : question posée par l'agent, réponse du candidat. */
  historique?: { role: "agent" | "candidat"; texte: string }[];
  /** Intitulé du poste (titre de l'offre), s'il est renseigné. */
  titre_poste?: string | null;
  /** Nombre total de questions connues (posées + restantes) ; absent des anciennes réponses. */
  nb_questions_total?: number | null;
}

export interface TourEntretien extends EtatEntretien {
  reponse_agent: string | null;
  saisie_vide: boolean;
}
