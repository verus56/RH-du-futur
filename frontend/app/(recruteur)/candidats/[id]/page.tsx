"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, getCandidatDetail } from "@/lib/api";
import type { CandidatDetail, VerdictCode } from "@/lib/types";
import EvaluationPanel from "@/components/EvaluationPanel";
import FicheAlertes, { FicheDonneesEcartees } from "@/components/FicheAlertes";
import FicheDecision from "@/components/FicheDecision";
import FicheCriteres from "@/components/FicheCriteres";
import FicheEntretien from "@/components/FicheEntretien";
import FichePreEntretien from "@/components/FichePreEntretien";
import { FinalDecisionProvider } from "@/components/FinalDecisionDialog";
import FicheSynthese from "@/components/FicheSynthese";
import FicheTexte, { type OngletTexte } from "@/components/FicheTexte";
import { VERDICT_LABEL } from "@/components/ficheUtils";
import { usePreEntretien } from "@/components/usePreEntretien";
import { LinkButton } from "@/components/ui/Button";
import { Callout } from "@/components/ui/Callout";
import Icon from "@/components/ui/Icon";
import { LoadingAnnouncer, Skeleton } from "@/components/ui/Skeleton";

const INTERVALLE_MS = 5000;

function ChargementFiche() {
  return (
    <div className="space-y-4">
      <LoadingAnnouncer>Chargement de la fiche…</LoadingAnnouncer>
      <div aria-hidden="true" className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="space-y-3 rounded-lg border border-line bg-surface p-5">
          <Skeleton className="h-3 w-24" />
          <Skeleton className="h-9 w-2/3" />
          <Skeleton className="h-8 w-48" />
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-4 w-5/6" />
        </div>
        <div className="space-y-3 rounded-lg border border-line bg-surface p-5">
          <Skeleton className="h-6 w-1/2" />
          <Skeleton className="h-11 w-full" />
        </div>
      </div>
    </div>
  );
}

export default function FicheCandidatPage() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  const [candidat, setCandidat] = useState<CandidatDetail | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  const [citation, setCitation] = useState<string | null>(null);
  const [onglet, setOnglet] = useState<OngletTexte>("anonymise");
  const [verdictRecalcule, setVerdictRecalcule] = useState<{ avant: VerdictCode | null; apres: VerdictCode } | null>(null);
  const dernierVerdict = useRef<VerdictCode | null | undefined>(undefined);
  const [rechargement, setRechargement] = useState(0);

  const recharger = useCallback(() => setRechargement((n) => n + 1), []);
  const pre = usePreEntretien(candidat, recharger);

  // Chargement initial, puis rafraîchissement tant que le candidat peut encore agir
  // (lien généré / pré-entretien en cours) ou que le CV est en cours d'analyse.
  useEffect(() => {
    let annule = false;
    let minuteur: ReturnType<typeof setTimeout> | null = null;

    async function charger(premier: boolean) {
      try {
        const c = await getCandidatDetail(id);
        if (annule) return;
        if (dernierVerdict.current !== undefined && c.verdict && c.verdict !== dernierVerdict.current) {
          setVerdictRecalcule({ avant: dernierVerdict.current, apres: c.verdict });
        }
        dernierVerdict.current = c.verdict;
        setCandidat(c);
        setErreur(null);
        const surveille =
          c.etat_traitement === "en_cours" ||
          c.etat_pre_entretien === "invite" ||
          c.etat_pre_entretien === "en_cours";
        if (surveille) minuteur = setTimeout(() => void charger(false), INTERVALLE_MS);
      } catch (e) {
        if (annule) return;
        if (premier) {
          setErreur(
            e instanceof ApiError && e.status === 404
              ? "Candidat introuvable."
              : "Impossible de charger la fiche. Vérifiez votre connexion et réessayez.",
          );
        } else {
          minuteur = setTimeout(() => void charger(false), INTERVALLE_MS); // réseau instable : on réessaie
        }
      }
    }

    void charger(true);
    return () => {
      annule = true;
      if (minuteur) clearTimeout(minuteur);
    };
  }, [id, rechargement]);

  // Ancre #fiche-decision : la fiche se charge après la navigation.
  const chargee = candidat !== null;
  useEffect(() => {
    if (chargee && window.location.hash === "#fiche-decision") {
      document.getElementById("fiche-decision")?.scrollIntoView({ block: "center" });
    }
  }, [chargee]);

  function citer(c: string) {
    setCitation(c);
    setOnglet("anonymise");
  }

  if (erreur) {
    return (
      <div className="space-y-4">
        <Callout tone="danger">{erreur}</Callout>
        <LinkButton href="/" icon="back">
          Retour aux offres
        </LinkButton>
      </div>
    );
  }
  if (!candidat) return <ChargementFiche />;

  const sansAnalyse = candidat.etat_traitement === "a_traiter_manuellement";
  const surveille = candidat.etat_pre_entretien === "invite" || candidat.etat_pre_entretien === "en_cours";

  return (
    <FinalDecisionProvider onDone={recharger}>
    <div className="space-y-4">
      <Link
        href={`/offres/${candidat.offre_id}`}
        className="inline-flex min-h-touch items-center gap-1.5 text-small font-medium text-ink no-underline hover:underline"
      >
        <Icon name="back" /> Retour à l&apos;offre
      </Link>

      <FicheAlertes alertes={candidat.alertes} />

      {verdictRecalcule && (
        <Callout tone="info" role="status" title="Verdict recalculé après le pré-entretien">
          {verdictRecalcule.avant ? `${VERDICT_LABEL[verdictRecalcule.avant]} → ` : ""}
          {VERDICT_LABEL[verdictRecalcule.apres]}. Les statuts des critères ci-dessous tiennent compte des réponses du
          candidat.
        </Callout>
      )}

      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-4 lg:grid-cols-[minmax(0,1fr)_23rem]">
        <div className="min-w-0 space-y-4 lg:col-start-1 lg:row-start-1">
          <FicheSynthese candidat={candidat} />
          <FicheDonneesEcartees alertes={candidat.alertes} />
          {!sansAnalyse && <EvaluationPanel candidat={candidat} onChanged={recharger} />}
        </div>

        <aside
          aria-label="Pré-entretien et décision"
          className="space-y-4 lg:col-start-2 lg:row-span-4 lg:row-start-1"
        >
          <FichePreEntretien candidat={candidat} pre={pre} onChanged={recharger} />
          {surveille && (
            <p role="status" className="flex items-center gap-2 text-small text-ink-mute">
              <Icon name="refresh" size={14} /> Mise à jour automatique toutes les 5 secondes.
            </p>
          )}
          <FicheDecision candidat={candidat} onChanged={recharger} />
        </aside>

        {!sansAnalyse && (
          <div className="min-w-0 lg:col-start-1 lg:row-start-2">
            <FicheCriteres candidat={candidat} citationActive={citation} onCiter={citer} />
          </div>
        )}
        <div className="min-w-0 lg:col-start-1 lg:row-start-3">
          <FicheEntretien candidat={candidat} />
        </div>
        <div className="min-w-0 lg:col-start-1 lg:row-start-4">
          <FicheTexte
            candidat={candidat}
            onglet={onglet}
            onOnglet={setOnglet}
            citationActive={citation}
          />
        </div>
      </div>
    </div>
    </FinalDecisionProvider>
  );
}
