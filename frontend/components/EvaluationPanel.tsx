"use client";

/**
 * Évaluation finale (aide à la décision), tâche 24.1.
 *
 * Usage (intégré à la fiche candidat par la tâche 24.3) :
 *
 *   <EvaluationPanel candidat={candidat} onChanged={recharger} />
 *
 * `candidat` est la réponse de GET /api/candidats/{id} ; `onChanged` recharge cette réponse
 * (appelée après « Recalculer / Relancer » et, toutes les 4 s, tant que l'évaluation est en cours).
 * Le panneau est volontairement distinct de la suggestion du moteur de règles (Verdict).
 */

import { useEffect, useState } from "react";
import { ApiError, relancerEvaluation } from "@/lib/api";
import { libelleEcartes, libelleSansIdentifiant, limitesAffichees } from "@/lib/evaluationAffichage";
import { CONFIANCE, ERREURS, RECOMMANDATION } from "@/lib/kanbanTexts";
import type {
  AnalyseReponse,
  CandidatDetail,
  EvaluationContenu,
  NiveauConfiance,
  RecommandationValeur,
} from "@/lib/types";
import { MISSING_VAR_NAME } from "./HealthBanner";
import { Badge, type Tone } from "./ui/Badge";
import { Button } from "./ui/Button";
import { Callout, InlineFeedback } from "./ui/Callout";
import { Card, Label } from "./ui/Card";
import Icon, { type IconName } from "./ui/Icon";
import { Skeleton } from "./ui/Skeleton";

export const MENTION_AIDE = "Aide à la décision : la décision appartient au Recruteur";
const INTERVALLE_SUIVI_MS = 4000;

const CONFIANCE_TONE: Record<NiveauConfiance, Tone> = { faible: "warn", moyen: "info", eleve: "ok" };
const RECO_TONE: Record<RecommandationValeur, Tone> = { accepter: "ok", refuser: "danger", approfondir: "warn" };
const RECO_ICON: Record<RecommandationValeur, IconName> = { accepter: "check", refuser: "close", approfondir: "list" };
const ADEQUATION: Record<AnalyseReponse["adequation"], { label: string; tone: Tone; icon: IconName }> = {
  adequate: { label: "Adéquate", tone: "ok", icon: "check" },
  partielle: { label: "Partielle", tone: "warn", icon: "alert" },
  insuffisante: { label: "Insuffisante", tone: "danger", icon: "close" },
  non_precisee: { label: "Non précisée", tone: "neutral", icon: "info" },
};

function dateLongue(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? ""
    : d.toLocaleString("fr-FR", { day: "2-digit", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

const motifCleManquante = (motif: string | null | undefined) => !!motif && /cl[ée]\s+api/i.test(motif);

type Etat = "en_cours" | "echec" | "indisponible" | "non_applicable" | "absent" | "termine";

function etatDe(c: CandidatDetail): Etat {
  const st = c.statut_evaluation;
  if (st === "non_applicable") return "non_applicable";
  if (st === "en_cours") return "en_cours";
  if (st === "echec") return motifCleManquante(c.evaluation_motif_echec) ? "indisponible" : "echec";
  if (c.evaluation) return "termine";
  return "absent";
}

// --- Sous-composants ---

function Quote({ children }: { children: string }) {
  return (
    <blockquote className="mt-2 border-l-4 border-signal bg-sunken px-3 py-2 font-mono text-small text-ink-soft">
      {children}
    </blockquote>
  );
}

function ScoreGauge({ score }: { score: number }) {
  const v = Math.max(0, Math.min(100, Math.round(score)));
  return (
    <div className="min-w-[10rem]" data-testid="evaluation-score">
      <p className="font-display text-numeral font-bold leading-none text-ink">
        {v}
        <span className="text-h3 font-semibold text-ink-mute"> / 100</span>
      </p>
      <div
        role="meter"
        aria-label="Score global sur 100"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={v}
        className="mt-2 h-2.5 w-full overflow-hidden rounded-sm border border-line-strong bg-sunken"
      >
        <div className="h-full bg-ink" style={{ width: `${v}%` }} />
      </div>
    </div>
  );
}

function SectionTitre({ id, children, count }: { id: string; children: string; count?: number }) {
  return (
    <h3 id={id} className="flex items-center gap-2 text-h3">
      {children}
      {count !== undefined && <span className="font-mono text-small font-medium text-ink-mute">({count})</span>}
    </h3>
  );
}

function PointsForts({ contenu }: { contenu: EvaluationContenu }) {
  return (
    <details className="mt-6 group border border-line rounded-lg p-4 bg-paper">
      <summary className="cursor-pointer font-semibold text-h3 flex items-center gap-2 user-select-none hover:text-info">
        <Icon name="chevron" size={20} className="transition-transform group-open:rotate-90" />
        <SectionTitre id="eval-forts" count={contenu.points_forts.length}>
          Points forts
        </SectionTitre>
      </summary>
      <div className="mt-4">
        {contenu.points_forts.length === 0 ? (
          <p className="text-small text-ink-soft">Aucun point fort étayé par une citation.</p>
        ) : (
          <ul className="space-y-3">
            {contenu.points_forts.map((p, i) => (
              <li key={i} className="rounded border border-line bg-paper p-3">
                <div className="flex flex-wrap items-start gap-2">
                  <Badge tone={p.source === "cv" ? "neutral" : "info"} icon={p.source === "cv" ? "file" : "mic"}>
                    {p.source === "cv" ? "CV" : "Entretien"}
                  </Badge>
                  <p className="min-w-0 flex-1 text-body text-ink">{libelleSansIdentifiant(p.texte)}</p>
                </div>
                <Quote>{p.citation}</Quote>
              </li>
            ))}
          </ul>
        )}
      </div>
    </details>
  );
}

function CompetencesManquantes({ contenu }: { contenu: EvaluationContenu }) {
  return (
    <details className="mt-6 group border border-line rounded-lg p-4 bg-paper">
      <summary className="cursor-pointer font-semibold text-h3 flex items-center gap-2 user-select-none hover:text-info">
        <Icon name="chevron" size={20} className="transition-transform group-open:rotate-90" />
        <SectionTitre id="eval-manquantes" count={contenu.competences_manquantes.length}>
          Compétences manquantes
        </SectionTitre>
      </summary>
      <div className="mt-4">
        {contenu.competences_manquantes.length === 0 ? (
          <p className="text-small text-ink-soft">Aucune compétence manquante signalée.</p>
        ) : (
          <ul className="space-y-2">
            {contenu.competences_manquantes.map((m, i) => (
              <li key={i} className="rounded border border-line bg-paper p-3">
                <p className="font-semibold text-ink">{m.critere_libelle}</p>
                <p className="mt-0.5 text-small text-ink-soft">{libelleSansIdentifiant(m.explication)}</p>
              </li>
            ))}
          </ul>
        )}
      </div>
    </details>
  );
}

function AnalyseReponses({ contenu }: { contenu: EvaluationContenu }) {
  return (
    <details className="mt-6 group border border-line rounded-lg p-4 bg-paper">
      <summary className="cursor-pointer font-semibold text-h3 flex items-center gap-2 user-select-none hover:text-info">
        <Icon name="chevron" size={20} className="transition-transform group-open:rotate-90" />
        <SectionTitre id="eval-analyse" count={contenu.analyse_reponses.length}>
          Analyse des réponses à l&apos;entretien
        </SectionTitre>
      </summary>
      <div className="mt-4">
        {contenu.analyse_reponses.length === 0 ? (
          <p className="text-small text-ink-soft">Aucune réponse analysée.</p>
        ) : (
          <ol className="space-y-3">
            {contenu.analyse_reponses.map((a, i) => {
              const adq = ADEQUATION[a.adequation];
              return (
                <li key={`${a.question_id}-${i}`} className="rounded border border-line bg-paper p-3">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <p className="min-w-0 flex-1 font-semibold text-ink">{a.question}</p>
                    <Badge tone={adq.tone} icon={adq.icon}>
                      {adq.label}
                    </Badge>
                  </div>
                  <p className="mt-1 text-body text-ink-soft">{libelleSansIdentifiant(a.resume)}</p>
                  {a.vigilance && (
                    <p className="mt-2 flex items-start gap-2 text-small font-medium text-warn">
                      <Icon name="alert" size={16} className="mt-0.5 shrink-0" />
                      <span>
                        <span className="font-semibold">Point de vigilance : </span>
                        {libelleSansIdentifiant(a.vigilance)}
                      </span>
                    </p>
                  )}
                  {a.citation && <Quote>{a.citation}</Quote>}
                </li>
              );
            })}
          </ol>
        )}
      </div>
    </details>
  );
}

function Limites({ contenu }: { contenu: EvaluationContenu }) {
  const { limites, nbEcartes, details } = limitesAffichees(contenu);
  const visible = contenu.niveau_confiance === "faible" || limites.length > 0 || nbEcartes > 0;
  if (!visible) return null;
  return (
    <section aria-labelledby="eval-limites" className="mt-6">
      <h3 id="eval-limites" className="text-h3">
        Limites de l&apos;évaluation
      </h3>
      <Callout tone="warn" className="mt-3" data-testid="evaluation-limites">
        {contenu.niveau_confiance === "faible" && (
          <p>Confiance faible : le score est indicatif. Relisez la fiche (réponses et citations) avant de décider.</p>
        )}
        {limites.length > 0 && (
          <ul className="list-disc space-y-1 pl-5">
            {limites.map((l, i) => (
              <li key={i}>{l}</li>
            ))}
          </ul>
        )}
        {nbEcartes > 0 && (
          <div className={limites.length > 0 || contenu.niveau_confiance === "faible" ? "mt-2" : ""}>
            <p data-testid="evaluation-ecartes">{libelleEcartes(nbEcartes)}.</p>
            <details className="mt-1">
              <summary className="min-h-touch cursor-pointer py-2 text-small font-medium underline">
                Détails techniques
              </summary>
              <ul className="list-disc space-y-1 pl-5 text-micro">
                {details.map((d, i) => (
                  <li key={i}>{d}</li>
                ))}
              </ul>
            </details>
          </div>
        )}
      </Callout>
    </section>
  );
}

function Contenu({ contenu }: { contenu: EvaluationContenu }) {
  const reco = contenu.recommandation;
  return (
    <>
      <div className="mt-4 flex flex-wrap items-start gap-x-8 gap-y-4">
        <ScoreGauge score={contenu.score_global} />
        <div className="min-w-0 flex-1 basis-64">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={CONFIANCE_TONE[contenu.niveau_confiance]} icon="shield">
              {CONFIANCE[contenu.niveau_confiance]}
            </Badge>
            <Badge tone={RECO_TONE[reco.valeur]} icon={RECO_ICON[reco.valeur]}>
              Recommandation : {RECOMMANDATION[reco.valeur]}
            </Badge>
          </div>
          <h3 className="mt-3 text-small font-semibold uppercase tracking-wide text-ink-mute">Argumentaire</h3>
          <p className="mt-1 max-w-prose text-body text-ink">{libelleSansIdentifiant(reco.argumentaire)}</p>
        </div>
      </div>
      <Limites contenu={contenu} />
      <PointsForts contenu={contenu} />
      <CompetencesManquantes contenu={contenu} />
      <AnalyseReponses contenu={contenu} />
    </>
  );
}

// --- Panneau ---

export default function EvaluationPanel({
  candidat,
  onChanged,
}: {
  candidat: CandidatDetail;
  onChanged?: () => void | Promise<void>;
}) {
  const [envoi, setEnvoi] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  const etat = etatDe(candidat);

  // Suivi simple tant que l'évaluation est en cours (le parent recharge la fiche).
  useEffect(() => {
    if (etat !== "en_cours" || !onChanged) return;
    const t = setInterval(() => void onChanged(), INTERVALLE_SUIVI_MS);
    return () => clearInterval(t);
  }, [etat, onChanged]);

  async function relancer() {
    setEnvoi(true);
    setErreur(null);
    try {
      await relancerEvaluation(candidat.id);
      await onChanged?.();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) setErreur(e.message || ERREURS.evaluationNonCloturee);
      else setErreur(ERREURS.action);
    } finally {
      setEnvoi(false);
    }
  }

  const clos = candidat.pre_entretien === "cloture" || candidat.etat_pre_entretien === "termine";
  const contenu = candidat.evaluation ?? null;
  const modele = candidat.evaluation_modele;
  const calculee = dateLongue(candidat.evaluation_calculee_le);

  const actionRelance = (libelle: string, variant: "primary" | "secondary" = "secondary") => (
    <div>
      <Button
        variant={variant}
        icon="refresh"
        onClick={relancer}
        loading={envoi}
        disabled={etat === "en_cours" || !clos}
      >
        {libelle}
      </Button>
      <InlineFeedback error={erreur} />
    </div>
  );

  return (
    <Card as="section" aria-labelledby="evaluation-titre" className="p-4 sm:p-5" data-testid="evaluation-panel">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="evaluation-titre">Évaluation finale (IA)</h2>
        <Badge tone="info" icon="info">
          Distincte de la suggestion du moteur de règles
        </Badge>
      </div>

      <p
        className="mt-3 flex items-start gap-2 rounded border-2 border-ink bg-signal px-3 py-2 text-small font-semibold text-ink"
        data-testid="evaluation-mention"
      >
        <Icon name="shield" size={18} className="mt-0.5 shrink-0" />
        {MENTION_AIDE}
      </p>
      <p className="mt-2 text-micro text-ink-mute">
        Le verdict de tri (À rencontrer, À examiner, Non retenu) est une suggestion calculée par des règles à partir
        du CV. Cette évaluation, générée par une IA après l&apos;entretien, est un avis séparé : elle ne modifie ni le
        verdict ni aucune décision.
      </p>

      <div aria-live="polite" className="mt-4">
        {etat === "en_cours" && (
          <div data-testid="evaluation-en-cours">
            <p role="status" className="flex items-center gap-2 font-medium text-info">
              <span className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-info border-t-transparent motion-reduce:animate-none" aria-hidden="true" />
              Évaluation en cours. Elle s&apos;affichera ici dès qu&apos;elle sera prête.
            </p>
            <div aria-hidden="true" className="mt-4 space-y-3">
              <Skeleton className="h-12 w-40" />
              <Skeleton className="h-3 w-full" />
              <Skeleton className="h-3 w-5/6" />
              <Skeleton className="h-20 w-full" />
            </div>
          </div>
        )}

        {etat === "absent" && (
          <Callout tone="neutral" title="Pas encore d'évaluation" data-testid="evaluation-absente">
            {clos
              ? "Aucune évaluation n'a été calculée pour ce candidat."
              : "L'évaluation se lance automatiquement quand le pré-entretien du candidat est clos. Elle apparaîtra ici ensuite."}
          </Callout>
        )}

        {etat === "non_applicable" && (
          <Callout tone="neutral" title="Refus direct : aucune évaluation" data-testid="evaluation-non-applicable">
            Ce candidat a été refusé sans entretien, il n&apos;y a donc rien à évaluer.
          </Callout>
        )}

        {etat === "indisponible" && (
          <Callout tone="danger" title="Évaluation indisponible" data-testid="evaluation-indisponible">
            Évaluation indisponible : clé API manquante (variable {MISSING_VAR_NAME}). Renseignez-la côté serveur,
            puis relancez l&apos;évaluation.
          </Callout>
        )}

        {etat === "echec" && (
          <Callout tone="danger" title="L'évaluation a échoué" data-testid="evaluation-echec">
            <p>{ERREURS.evaluationEchec}</p>
            {candidat.evaluation_motif_echec && (
              <p className="mt-1">
                Motif : <span className="font-mono">{candidat.evaluation_motif_echec}</span>
              </p>
            )}
          </Callout>
        )}
      </div>

      {etat === "absent" && clos && <div className="mt-3">{actionRelance("Relancer l'évaluation", "primary")}</div>}

      {(etat === "echec" || etat === "indisponible") && <div className="mt-3">{actionRelance("Relancer l'évaluation", "primary")}</div>}

      {contenu && (etat === "termine" || etat === "echec" || etat === "indisponible") && (
        <div className="mt-4">
          {etat !== "termine" && (
            <p className="mb-2 text-small font-medium text-ink-soft">Dernière évaluation valide conservée :</p>
          )}
          <Label>Résultat</Label>
          <Contenu contenu={contenu} />
        </div>
      )}

      {etat === "termine" && (
        <footer className="mt-6 flex flex-wrap items-end justify-between gap-3 border-t border-dashed border-line-strong pt-4">
          <p className="font-mono text-micro text-ink-mute">
            {modele && <span>Modèle : {modele}</span>}
            {modele && calculee && <span> · </span>}
            {calculee && <span>Calculée le {calculee}</span>}
          </p>
          {actionRelance("Recalculer l'évaluation")}
        </footer>
      )}
    </Card>
  );
}
