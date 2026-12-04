"use client";

// Décision finale depuis la Fiche_Synthèse (exigences 8.6, 9.14, 22). Les boutons dépendent de la
// colonne du candidat : depuis le tri, seulement « Refuser » ; depuis la décision, « Accepter » ou
// « Refuser » ; une fois décidé, un badge et « Annuler la décision ». Les libellés viennent de kanbanTexts.
import { useState } from "react";
import { ApiError, annulerDecision } from "@/lib/api";
import { ACTIONS, CARTES, ERREURS, messageErreurKanban, nomAffichage } from "@/lib/kanbanTexts";
import type { CandidatDetail } from "@/lib/types";
import { useFinalDecision } from "./FinalDecisionDialog";
import { dateCourte } from "./ficheUtils";
import { Badge } from "./ui/Badge";
import { Button } from "./ui/Button";
import { Card } from "./ui/Card";
import { InlineFeedback } from "./ui/Callout";

export default function FicheDecision({
  candidat,
  onChanged,
}: {
  candidat: CandidatDetail;
  onChanged?: () => void;
}) {
  const { openDecision } = useFinalDecision();
  const [occupe, setOccupe] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);

  const nom = nomAffichage(candidat);
  const colonne = candidat.colonne ?? "tri";
  const decision = candidat.decision_finale ?? null;
  const accepte = decision === "accepter";
  const cible = { id: candidat.id, nom, statut_evaluation: candidat.statut_evaluation ?? null };

  async function annuler() {
    setOccupe(true);
    setErreur(null);
    try {
      await annulerDecision(candidat.id);
      onChanged?.();
    } catch (e) {
      setErreur(e instanceof ApiError ? messageErreurKanban(e.code, e.message) : ERREURS.action);
    } finally {
      setOccupe(false);
    }
  }

  return (
    <Card as="section" aria-labelledby="fiche-decision-titre" id="fiche-decision" className="p-4 sm:p-5" data-testid="fiche-decision">
      <h2 id="fiche-decision-titre" className="text-h3">
        {CARTES.decision}
      </h2>

      {decision ? (
        <div className="mt-3 space-y-3">
          <p className="flex flex-wrap items-center gap-2" data-testid="decision-fiche">
            <Badge tone={accepte ? "ok" : "danger"} icon={accepte ? "check" : "close"}>
              {accepte ? CARTES.accepte : CARTES.refuse}
            </Badge>
            {candidat.decision_finale_le && (
              <span className="text-small text-ink-soft">
                {CARTES.decisionLe} {dateCourte(candidat.decision_finale_le)}
              </span>
            )}
            {candidat.decision_finale_message_statut && (
              <span className="text-small text-ink-soft">
                {CARTES.message} :{" "}
                {candidat.decision_finale_message_statut === "envoyé (simulé)"
                  ? CARTES.messageEnvoye
                  : CARTES.messageBrouillon}
              </span>
            )}
          </p>
          <Button icon="back" loading={occupe} disabled={occupe} onClick={() => void annuler()}>
            {ACTIONS.annulerDecision}
          </Button>
        </div>
      ) : colonne === "entretien" ? (
        <p className="mt-3 text-small text-ink-soft">
          La décision se prend une fois l&apos;entretien clôturé. Vous pouvez refuser depuis la colonne de tri.
        </p>
      ) : (
        <div className="mt-3 flex flex-wrap gap-2">
          {colonne === "decision" && (
            <Button
              variant="primary"
              icon="check"
              aria-label={`${ACTIONS.accepter} ${nom}`}
              onClick={() => openDecision(cible, "accepter")}
            >
              {ACTIONS.accepter}
            </Button>
          )}
          <Button
            variant="danger"
            icon="close"
            aria-label={`${ACTIONS.refuser} ${nom}`}
            onClick={() => openDecision(cible, "refuser")}
          >
            {ACTIONS.refuser}
          </Button>
        </div>
      )}

      <InlineFeedback error={erreur} />
    </Card>
  );
}
