import type { CandidatResume, Colonne } from "@/lib/types";
import type { ColonneCommuneProps } from "./types";

/** Fabrique la fonction de rendu d'une carte pour une colonne et un sous-groupe. */
export function fabriqueRendu(
  { Carte, actions, occupes, relances }: ColonneCommuneProps,
  colonne: Colonne,
  sousGroupe: string | null,
) {
  return function rendre(c: CandidatResume) {
    return (
      <Carte
        key={c.id}
        candidat={c}
        colonne={colonne}
        sousGroupe={sousGroupe}
        occupe={occupes?.has(c.id) ?? false}
        relanceEnCours={relances?.has(c.id) ?? false}
        {...actions}
      />
    );
  };
}

/** Clé du compteur d'un sous-groupe dans compteurs_sous_groupes. */
export const cleSousGroupe = (colonne: Colonne, sg: string) => `${colonne}.${sg}`;
