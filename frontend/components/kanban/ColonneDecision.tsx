"use client";

import { useId, useState, type ReactNode } from "react";
import { SOUS_GROUPES_DECISION } from "@/lib/kanbanTexts";
import Icon from "../ui/Icon";
import {
  filtrer,
  formaterCompteur,
  KanbanColumn,
  ListeCartes,
  PAR_PAGE,
  SousGroupe,
  type FiltreVerdict,
} from "./KanbanColumn";
import { cleSousGroupe, fabriqueRendu } from "./rendreCarte";
import type { ColonneCommuneProps } from "./types";

function sousGroupeDe(c: { sous_groupe?: string | null; decision_finale?: string | null }): string {
  if (c.sous_groupe) return c.sous_groupe;
  if (c.decision_finale === "accepter") return "acceptes";
  if (c.decision_finale === "refuser") return "refuses";
  return "sans_decision";
}

/** Sous-groupe repliable (Acceptés, Refusés) : bouton avec aria-expanded. */
function GroupeRepliable({
  titre,
  compteur,
  accent,
  children,
}: {
  titre: string;
  compteur: ReactNode;
  accent: string;
  children: ReactNode;
}) {
  const id = useId();
  const [ouvert, setOuvert] = useState(false);
  return (
    <section aria-labelledby={`${id}-t`} className={`border-l-4 pl-3 ${accent}`}>
      <h3 id={`${id}-t`} className="text-body">
        <button
          type="button"
          aria-expanded={ouvert}
          aria-controls={`${id}-c`}
          onClick={() => setOuvert(!ouvert)}
          className="flex min-h-touch w-full items-center gap-2 rounded text-left sm:min-h-9"
        >
          <Icon name="chevron" className={`transition-transform duration-150 ${ouvert ? "rotate-90" : ""}`} />
          {titre}
          <span className="font-mono text-small text-ink-soft">{compteur}</span>
        </button>
      </h3>
      <div id={`${id}-c`} hidden={!ouvert} className="mt-2">
        {children}
      </div>
    </section>
  );
}

/** Colonne « Évaluation et décision finale » : candidats sans décision en tête, puis Acceptés et Refusés repliables. */
export default function ColonneDecision(props: ColonneCommuneProps) {
  const { candidats, total, compteursSousGroupes } = props;
  const [filtre, setFiltre] = useState<FiltreVerdict>("tous");
  const groupe = (sg: string) => {
    const tous = candidats.filter((c) => sousGroupeDe(c) === sg);
    return {
      items: filtrer(tous, filtre),
      totalGroupe: compteursSousGroupes?.[cleSousGroupe("decision", sg)] ?? tous.length,
    };
  };
  const sans = groupe("sans_decision");
  const acc = groupe("acceptes");
  const ref = groupe("refuses");
  const f = filtre !== "tous";
  return (
    <KanbanColumn
      colonne="decision"
      total={total ?? candidats.length}
      filtre={filtre}
      onFiltre={setFiltre}
      filtrable={candidats.length > PAR_PAGE}
      consigne="Évaluation IA : aide à la décision, la décision appartient au recruteur."
      vide={candidats.length === 0}
    >
      <SousGroupe
        titre={SOUS_GROUPES_DECISION.sans_decision}
        compteur={formaterCompteur(sans.items.length, sans.totalGroupe, filtre)}
        filtre={f}
        accent="border-signal"
      >
        <ListeCartes
          key={filtre}
          items={sans.items}
          rendu={fabriqueRendu(props, "decision", "sans_decision")}
          vide="Aucun candidat en attente de décision."
        />
      </SousGroupe>
      <GroupeRepliable
        titre={SOUS_GROUPES_DECISION.acceptes}
        compteur={formaterCompteur(acc.items.length, acc.totalGroupe, filtre)}
        accent="border-ok"
      >
        <ListeCartes key={filtre} items={acc.items} rendu={fabriqueRendu(props, "decision", "acceptes")} />
      </GroupeRepliable>
      <GroupeRepliable
        titre={SOUS_GROUPES_DECISION.refuses}
        compteur={formaterCompteur(ref.items.length, ref.totalGroupe, filtre)}
        accent="border-danger"
      >
        <ListeCartes key={filtre} items={ref.items} rendu={fabriqueRendu(props, "decision", "refuses")} />
      </GroupeRepliable>
    </KanbanColumn>
  );
}
