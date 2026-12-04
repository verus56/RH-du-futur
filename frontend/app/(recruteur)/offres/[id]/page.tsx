"use client";

import { useMemo } from "react";
import { useParams } from "next/navigation";
import { FinalDecisionProvider, useFinalDecision } from "@/components/FinalDecisionDialog";
import KanbanBoard from "@/components/kanban/KanbanBoard";
import { MSG_ACTUALISATION, traitementEnCours, useKanbanOffre } from "@/components/kanban/useKanbanOffre";
import OffreEntete from "@/components/OffreEntete";
import UploadZone from "@/components/UploadZone";
import { Callout } from "@/components/ui/Callout";
import { Spinner } from "@/components/ui/Icon";
import { Label } from "@/components/ui/Card";
import { Skeleton } from "@/components/ui/Skeleton";
import type { CarteActions } from "@/components/kanban/types";
import { nomAffichage } from "@/lib/kanbanTexts";
import type { CandidatResume } from "@/lib/types";

function Contenu({ offreId, kanban }: { offreId: string; kanban: ReturnType<typeof useKanbanOffre> }) {
  const { openDecision } = useFinalDecision();
  const { actions, candidats, liste, offre } = kanban;

  const carteActions: CarteActions = useMemo(() => {
    const decider = (c: CandidatResume, type: "accepter" | "refuser") =>
      openDecision(
        { id: c.id, nom: nomAffichage(c), statut_evaluation: c.statut_evaluation ?? null },
        type,
      );
    return {
      onSelectionner: (c) => void actions.selectionner(c),
      onRefuser: (c) => decider(c, "refuser"),
      onAccepter: (c) => decider(c, "accepter"),
      onRetirer: (c, confirme) => void actions.retirerSelection(c, confirme),
      onAnnuler: (c) => void actions.annuler(c),
      onRelancerEvaluation: (c) => void actions.relancer(c),
    };
  }, [actions, openDecision]);

  const nbTraitement = candidats.filter((c) => c.etat_traitement === "en_cours").length;

  return (
    <div className="space-y-6">
      <OffreEntete offreId={offreId} offre={offre} onOffre={kanban.setOffre} />

      <UploadZone offreId={offreId} onDepose={kanban.rafraichir} />

      {kanban.introuvable && <Callout tone="danger">Offre introuvable.</Callout>}

      <section aria-labelledby="titre-candidats" className="space-y-3">
        <div className="flex flex-wrap items-end justify-between gap-2">
          <div>
            <Label>Tableau de suivi</Label>
            <h2 id="titre-candidats" className="mt-0.5">
              Candidats <span className="font-mono text-h3 text-ink-mute">{liste?.total ?? candidats.length}</span>
            </h2>
          </div>
        </div>

        <div role="status" className="min-h-5 space-y-1 text-small text-ink-soft" data-testid="statut-actualisation">
          {kanban.actualisationEchec && (
            <p className="flex items-center gap-2 font-medium text-warn" data-testid="actualisation-impossible">
              <Spinner />
              {MSG_ACTUALISATION}
            </p>
          )}
          {!kanban.actualisationEchec && traitementEnCours(candidats) && (
            <span className="inline-flex items-center gap-2">
              <Spinner />
              {nbTraitement > 0
                ? `${nbTraitement} CV en cours d'analyse, le tableau se met à jour automatiquement.`
                : "Évaluation en cours, le tableau se met à jour automatiquement."}
            </span>
          )}
        </div>

        {liste === null && !kanban.introuvable ? (
          <div className="grid gap-4 lg:grid-cols-3" aria-hidden="true">
            {[0, 1, 2].map((i) => (
              <div key={i} className="space-y-3 rounded-lg border border-line bg-sunken p-3">
                <Skeleton className="h-6 w-1/2" />
                <Skeleton className="h-24 w-full" />
                <Skeleton className="h-24 w-full" />
              </div>
            ))}
          </div>
        ) : liste ? (
          <KanbanBoard
            offreId={offreId}
            candidats={candidats}
            compteursColonnes={liste.compteurs_colonnes}
            compteursSousGroupes={liste.compteurs_sous_groupes}
            actions={carteActions}
            occupes={kanban.occupes}
            relances={kanban.relances}
            erreur={kanban.erreur}
          />
        ) : null}
      </section>
    </div>
  );
}

/** Page d'une offre : en-tête, dépôt de CV et tableau Kanban actualisé périodiquement. */
export default function OffreKanbanPage() {
  const params = useParams<{ id: string }>();
  const kanban = useKanbanOffre(params.id);
  return (
    <FinalDecisionProvider onDone={kanban.rafraichir}>
      <Contenu offreId={params.id} kanban={kanban} />
    </FinalDecisionProvider>
  );
}
