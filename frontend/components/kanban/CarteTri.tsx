"use client";

import { ACTIONS, CARTES, classeMotif, SOUS_GROUPES_TRI } from "@/lib/kanbanTexts";
import type { VerdictCode } from "@/lib/types";
import { VERDICT_ICON, VERDICT_LABEL, VERDICT_TONE } from "../ficheUtils";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import CarteBase, { AU_DESSUS, nomCandidat, PastillesCommunes } from "./CarteBase";
import type { CarteProps } from "./types";

const BARRE: Record<VerdictCode | "aucun", string> = {
  a_rencontrer: "border-l-ok",
  a_examiner: "border-l-warn",
  non_retenu: "border-l-neutral",
  aucun: "border-l-info",
};

/**
 * Carte de la colonne « Tri des CV ». Le verdict est un tampon pointillé explicitement présenté
 * comme la suggestion du moteur de règles ; la décision reste celle du recruteur.
 */
export default function CarteTri({ candidat, occupe, onSelectionner, onRefuser }: CarteProps) {
  const nom = nomCandidat(candidat);
  const verdict = candidat.verdict;
  const analyse = candidat.etat_traitement === "en_cours";
  const desactive = occupe || analyse;
  return (
    <CarteBase
      candidat={candidat}
      testId="carte-tri"
      barre={BARRE[candidat.groupe ?? "aucun"]}
      actions={
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            variant="primary"
            icon="check"
            className={AU_DESSUS}
            disabled={desactive}
            loading={occupe}
            aria-label={`${ACTIONS.selectionner} : ${nom}`}
            onClick={() => onSelectionner?.(candidat)}
          >
            {ACTIONS.selectionner}
          </Button>
          <Button
            size="sm"
            variant="danger"
            icon="close"
            className={AU_DESSUS}
            disabled={desactive}
            aria-label={`${ACTIONS.refuser} ${nom}`}
            onClick={() => onRefuser?.(candidat)}
          >
            {ACTIONS.refuser}
          </Button>
        </div>
      }
    >
      {verdict && (
        <div
          className="inline-flex flex-wrap items-center gap-x-2 gap-y-0.5 rounded-sm border border-dashed border-line-strong px-1.5 py-0.5"
          data-testid="tampon-verdict"
        >
          <span className="font-mono text-micro uppercase tracking-wider text-ink-mute">
            {CARTES.suggestionMoteur}
          </span>
          <Badge tone={VERDICT_TONE[verdict]} icon={VERDICT_ICON[verdict]} className="self-start">
            {VERDICT_LABEL[verdict]}
          </Badge>
        </div>
      )}
      {!verdict && candidat.sous_groupe === "sans_verdict" && (
        <p className="font-mono text-micro uppercase tracking-wider text-ink-mute">
          {SOUS_GROUPES_TRI.sans_verdict}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-1.5">
        <PastillesCommunes c={candidat} />
      </div>
      {candidat.motif_principal && (
        <p
          className={`line-clamp-2 text-small ${classeMotif(verdict, "text-ink-soft")}`}
          title={candidat.motif_principal}
          data-testid="motif-carte"
        >
          <span className="font-semibold">Motif : </span>
          {candidat.motif_principal}
        </p>
      )}
    </CarteBase>
  );
}
