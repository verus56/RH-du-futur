"use client";

import { useEffect, useState } from "react";
import { formaterAffiches, SOUS_GROUPES_TRI } from "@/lib/kanbanTexts";
import FiltreTri, { ecrireFiltreTri, lireFiltreTri, type FiltreTriValeur } from "./FiltreTri";
import { KanbanColumn, ListeCartes, SousGroupe } from "./KanbanColumn";
import { cleSousGroupe, fabriqueRendu } from "./rendreCarte";
import type { ColonneCommuneProps } from "./types";

const ORDRE = ["a_rencontrer", "a_examiner", "non_retenu", "sans_verdict"] as const;

const ACCENTS: Record<string, string> = {
  a_rencontrer: "border-ok",
  a_examiner: "border-warn",
  non_retenu: "border-neutral",
  sans_verdict: "border-info",
};

/**
 * Colonne « Tri des CV » : un seul couloir, trois sous-groupes de verdict suggéré par le système,
 * et une barre de filtre segmentée (remplace l'ancien sélecteur affiché au-delà de 20 candidats).
 * « Tous » montre les sous-groupes et « En cours d'analyse » ; un verdict n'affiche que son sous-groupe.
 */
export default function ColonneTri(props: ColonneCommuneProps) {
  const { candidats, total, compteursSousGroupes, offreId } = props;
  const [filtre, setFiltre] = useState<FiltreTriValeur>("tous");
  const [annonce, setAnnonce] = useState("");

  // Lecture après montage (cohérent avec le rendu serveur), puis à chaque changement d'offre.
  useEffect(() => {
    setFiltre(lireFiltreTri(offreId));
  }, [offreId]);

  const nombreTotal = total ?? candidats.length;
  const groupes = ORDRE.map((sg) => {
    const items = candidats.filter((c) => (c.sous_groupe ?? "sans_verdict") === sg);
    const totalGroupe = compteursSousGroupes?.[cleSousGroupe("tri", sg)] ?? items.length;
    return { sg, items, totalGroupe };
  });
  const visibles = groupes.filter(({ sg, totalGroupe }) =>
    filtre === "tous" ? !(sg === "sans_verdict" && totalGroupe === 0) : sg === filtre,
  );
  const affiches = visibles.reduce((n, g) => n + g.items.length, 0);
  const compteurs: Record<FiltreTriValeur, number> = {
    tous: groupes.reduce((n, g) => n + g.totalGroupe, 0),
    a_rencontrer: groupes[0].totalGroupe,
    a_examiner: groupes[1].totalGroupe,
    non_retenu: groupes[2].totalGroupe,
  };

  function choisir(v: FiltreTriValeur) {
    setFiltre(v);
    ecrireFiltreTri(offreId, v);
    const n = v === "tous" ? candidats.length : (groupes.find((g) => g.sg === v)?.items.length ?? 0);
    setAnnonce(formaterAffiches(n));
  }

  return (
    <KanbanColumn
      colonne="tri"
      total={nombreTotal}
      filtre="tous"
      onFiltre={() => {}}
      filtrable={false}
      consigne="Verdict suggéré par le système : la décision reste la vôtre."
      vide={nombreTotal === 0 && candidats.length === 0}
      entete={
        nombreTotal === 0 && candidats.length === 0 ? null : (
          <FiltreTri
            valeur={filtre}
            onChange={choisir}
            compteurs={compteurs}
            affiches={affiches}
            annonce={annonce}
          />
        )
      }
    >
      {visibles.map(({ sg, items, totalGroupe }) => (
        <SousGroupe
          key={sg}
          titre={SOUS_GROUPES_TRI[sg]}
          compteur={String(totalGroupe)}
          accent={ACCENTS[sg]}
        >
          <ListeCartes items={items} rendu={fabriqueRendu(props, "tri", sg)} />
        </SousGroupe>
      ))}
    </KanbanColumn>
  );
}
