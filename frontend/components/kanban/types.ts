import type { ComponentType } from "react";
import type { CandidatResume, Colonne } from "@/lib/types";

/** Actions disponibles sur une carte ; chaque callback reçoit le candidat concerné. */
export interface CarteActions {
  onSelectionner?: (candidat: CandidatResume) => void;
  onRefuser?: (candidat: CandidatResume) => void;
  /** `confirme` vaut true quand le recruteur a confirmé le retrait d'un entretien déjà commencé. */
  onRetirer?: (candidat: CandidatResume, confirme?: boolean) => void;
  onAccepter?: (candidat: CandidatResume) => void;
  onAnnuler?: (candidat: CandidatResume) => void;
  onRelancerEvaluation?: (candidat: CandidatResume) => void;
}

/** Propriétés de la carte candidat (le composant réel est livré par la tâche 23.3). */
export interface CarteProps extends CarteActions {
  candidat: CandidatResume;
  colonne: Colonne;
  /** Sous-groupe d'affichage dans la colonne (null pour « Entretien à réaliser »). */
  sousGroupe: string | null;
  /** Une action est en cours sur ce candidat : boutons désactivés. */
  occupe?: boolean;
  /** Une relance d'évaluation est en cours pour ce candidat. */
  relanceEnCours?: boolean;
}

export type CarteComposant = ComponentType<CarteProps>;

/** Propriétés communes aux trois colonnes (et réutilisables par des onglets mobiles). */
export interface ColonneCommuneProps {
  candidats: CandidatResume[];
  /** Offre affichée (clé de persistance du filtre de la colonne Tri). */
  offreId?: string;
  /** Total de la colonne, hors filtres (compteurs_colonnes[colonne]). */
  total?: number;
  /** Totaux par sous-groupe, clé « colonne.sous_groupe » (compteurs_sous_groupes). */
  compteursSousGroupes?: Record<string, number>;
  actions: CarteActions;
  /** Identifiants des candidats dont une action est en cours. */
  occupes?: ReadonlySet<string>;
  relances?: ReadonlySet<string>;
  Carte: CarteComposant;
}
