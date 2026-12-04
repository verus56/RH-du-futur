"use client";

import type { ReactNode } from "react";
import {
  ACTIONS,
  CARTES,
  CONFIANCE,
  ERREURS,
  MENTIONS,
  RECOMMANDATION,
  STATUT_EVALUATION,
} from "@/lib/kanbanTexts";
import type { CandidatResume, RecommandationValeur } from "@/lib/types";
import { dateCourte } from "../ficheUtils";
import { Badge, type Tone } from "../ui/Badge";
import { Button } from "../ui/Button";
import Icon, { Spinner } from "../ui/Icon";
import CarteBase, { AU_DESSUS, nomCandidat, PastillesCommunes } from "./CarteBase";
import type { CarteProps } from "./types";

const TON_RECO: Record<RecommandationValeur, Tone> = { accepter: "ok", refuser: "danger", approfondir: "warn" };

/** Jauge compacte du score /100 : barre pleine d'encre sur fond neutre, valeur toujours écrite. */
function JaugeScore({ score }: { score: number }) {
  const valeur = Math.max(0, Math.min(100, Math.round(score)));
  return (
    <div className="flex items-center gap-2">
      <div
        role="meter"
        aria-label={`${CARTES.score} de l'évaluation IA`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={valeur}
        aria-valuetext={`${valeur} sur 100`}
        className="h-2 w-24 overflow-hidden rounded-sm border border-line-strong bg-sunken"
      >
        <div className="h-full bg-ink" style={{ width: `${valeur}%` }} />
      </div>
      <span className="font-mono text-small font-semibold text-ink">{valeur}/100</span>
    </div>
  );
}

/** Bloc « Évaluation IA (aide à la décision) », visuellement distinct du tampon de verdict. */
function BlocEvaluation({ c, relance }: { c: CandidatResume; relance: boolean }) {
  const statut = relance ? "en_cours" : c.statut_evaluation;
  const termine = statut === "termine" && c.score_global != null;
  const faible = c.niveau_confiance === "faible";
  let etat: ReactNode;
  if (statut === "en_cours") {
    etat = (
      <span role="status" className="inline-flex items-center gap-2 text-small font-medium text-info">
        <Spinner /> {STATUT_EVALUATION.en_cours}
      </span>
    );
  } else if (statut === "echec") {
    etat = (
      <span title={ERREURS.evaluationEchec}>
        <Badge tone="danger" icon="alert">
          {STATUT_EVALUATION.echec}
        </Badge>
        <span className="mt-1 block text-small text-danger">{ERREURS.evaluationEchec}</span>
      </span>
    );
  } else if (statut === "non_applicable") {
    etat = (
      <Badge tone="neutral" icon="info">
        {STATUT_EVALUATION.non_applicable}
      </Badge>
    );
  } else if (!termine) {
    etat = (
      <Badge tone="neutral" icon="info">
        {CARTES.evaluationIndisponible}
      </Badge>
    );
  } else {
    etat = (
      <div className="space-y-1.5">
        <JaugeScore score={c.score_global as number} />
        <div className="flex flex-wrap items-center gap-1.5">
          {c.niveau_confiance && (
            <Badge tone={faible ? "warn" : "neutral"} icon={faible ? "alert" : "info"}>
              {CONFIANCE[c.niveau_confiance]}
            </Badge>
          )}
          {c.recommandation && (
            <Badge tone={TON_RECO[c.recommandation]}>
              {CARTES.recommandation} : {RECOMMANDATION[c.recommandation].toLowerCase()}
            </Badge>
          )}
        </div>
        {faible && (
          <p
            role="note"
            data-testid="limites-evaluation"
            className="flex items-start gap-1.5 rounded-sm border border-warn-line bg-warn-bg p-1.5 text-small text-warn"
          >
            <Icon name="alert" size={16} className="mt-0.5" />
            {CARTES.limitesConfianceFaible}
          </p>
        )}
      </div>
    );
  }
  return (
    <section aria-label={CARTES.evaluationIa} className="rounded-sm border border-line bg-sunken p-2">
      <p className="mb-1 font-display text-micro font-semibold uppercase tracking-[0.12em] text-ink-mute">
        {CARTES.evaluationIa}
      </p>
      {etat}
      <p className="mt-1.5 text-micro text-ink-mute">{MENTIONS.scoreDistinctVerdict}</p>
    </section>
  );
}

/** Carte de la colonne « Évaluation et décision finale ». */
export default function CarteDecision({
  candidat,
  occupe,
  relanceEnCours,
  onAccepter,
  onRefuser,
  onAnnuler,
  onRelancerEvaluation,
}: CarteProps) {
  const nom = nomCandidat(candidat);
  const decision = candidat.decision_finale ?? null;
  const accepte = decision === "accepter";
  const statut = candidat.statut_evaluation ?? null;
  const relancable = statut === "termine" || statut === "echec";
  const msg = candidat.decision_finale_message_statut;
  return (
    <CarteBase
      candidat={candidat}
      testId="carte-decision"
      barre={decision ? (accepte ? "border-l-ok" : "border-l-danger") : "border-l-signal"}
      actions={
        <div className="flex flex-wrap gap-2">
          {!decision && (
            <>
              <Button
                size="sm"
                variant="primary"
                icon="check"
                className={AU_DESSUS}
                disabled={occupe}
                loading={occupe}
                aria-label={`${ACTIONS.accepter} ${nom}`}
                onClick={() => onAccepter?.(candidat)}
              >
                {ACTIONS.accepter}
              </Button>
              <Button
                size="sm"
                variant="danger"
                icon="close"
                className={AU_DESSUS}
                disabled={occupe}
                aria-label={`${ACTIONS.refuser} ${nom}`}
                onClick={() => onRefuser?.(candidat)}
              >
                {ACTIONS.refuser}
              </Button>
            </>
          )}
          {(relancable || relanceEnCours) && (
            <Button
              size="sm"
              icon="refresh"
              className={AU_DESSUS}
              disabled={occupe}
              loading={relanceEnCours}
              aria-label={`${ACTIONS.relancerEvaluation} : ${nom}`}
              onClick={() => onRelancerEvaluation?.(candidat)}
            >
              {ACTIONS.relancerEvaluation}
            </Button>
          )}
          {decision && (
            <Button
              size="sm"
              icon="back"
              className={AU_DESSUS}
              disabled={occupe}
              loading={occupe}
              aria-label={`${ACTIONS.annulerDecision} : ${nom}`}
              onClick={() => onAnnuler?.(candidat)}
            >
              {ACTIONS.annulerDecision}
            </Button>
          )}
        </div>
      }
    >
      <div className="flex flex-wrap items-center gap-1.5">
        {decision && (
          <Badge tone={accepte ? "ok" : "danger"} icon={accepte ? "check" : "close"}>
            {accepte ? CARTES.accepte : CARTES.refuse}
          </Badge>
        )}
        <PastillesCommunes c={candidat} />
      </div>
      {decision && (
        <p className="text-small text-ink-soft" data-testid="decision-carte">
          {candidat.decision_finale_le ? `${CARTES.decision} ${CARTES.decisionLe} ${dateCourte(candidat.decision_finale_le)}` : CARTES.decision}
          {msg && (
            <>
              {" · "}
              {CARTES.message} : {msg === "envoyé (simulé)" ? CARTES.messageEnvoye : CARTES.messageBrouillon}
            </>
          )}
        </p>
      )}
      <BlocEvaluation c={candidat} relance={Boolean(relanceEnCours)} />
    </CarteBase>
  );
}
