"use client";

import { useState } from "react";
import { filtrer, KanbanColumn, ListeCartes, PAR_PAGE, type FiltreVerdict } from "./KanbanColumn";
import { fabriqueRendu } from "./rendreCarte";
import type { ColonneCommuneProps } from "./types";

/** Colonne « Entretien à réaliser » : candidats sélectionnés, sans sous-groupe. */
export default function ColonneEntretien(props: ColonneCommuneProps) {
  const { candidats, total } = props;
  const [filtre, setFiltre] = useState<FiltreVerdict>("tous");
  const items = filtrer(candidats, filtre);
  return (
    <KanbanColumn
      colonne="entretien"
      total={total ?? candidats.length}
      filtre={filtre}
      onFiltre={setFiltre}
      filtrable={candidats.length > PAR_PAGE}
      consigne="Candidats sélectionnés : lien de pré-entretien et suivi des réponses."
      vide={candidats.length === 0}
    >
      <ListeCartes
        key={filtre}
        items={items}
        rendu={fabriqueRendu(props, "entretien", null)}
        vide="Aucun candidat ne correspond à ce verdict."
      />
    </KanbanColumn>
  );
}
