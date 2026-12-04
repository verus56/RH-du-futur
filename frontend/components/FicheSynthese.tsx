import { classeMotif, nomAffichage } from "@/lib/kanbanTexts";
import type { CandidatDetail, VerdictCode } from "@/lib/types";
import {
  VERDICT_ICON,
  VERDICT_LABEL,
  pointsForts,
  pointsVigilance,
} from "./ficheUtils";
import { Callout } from "./ui/Callout";
import { RefCode, refCandidat } from "./ui/Card";
import Icon from "./ui/Icon";

export const MENTION_AIDE_DECISION =
  "Le verdict est une aide à la décision, la décision appartient au recruteur.";

const TAMPON: Record<VerdictCode, string> = {
  a_rencontrer: "border-ok bg-ok-bg text-ok",
  a_examiner: "border-warn bg-warn-bg text-warn",
  non_retenu: "border-neutral bg-neutral-bg text-neutral",
};

/** Résumé tenant sur un écran : verdict, motif, 3 forces et 3 vigilances max (8.1). */
export default function FicheSynthese({ candidat }: { candidat: CandidatDetail }) {
  const manuel = candidat.etat_traitement === "a_traiter_manuellement";
  const forces = manuel ? [] : pointsForts(candidat);
  const vigilances = manuel ? [] : pointsVigilance(candidat);
  const verdict = candidat.verdict;

  return (
    <section
      aria-labelledby="fiche-resume"
      className="overflow-hidden rounded-lg border border-line bg-surface shadow-label"
    >
      <div className="flex items-center justify-between gap-3 border-b-2 border-dashed border-line-strong bg-sunken px-4 py-2">
        <span className="flex items-center gap-2">
          <RefCode>{refCandidat(candidat.id)}</RefCode>
          <span className="text-micro uppercase text-ink-mute">Fiche candidat</span>
        </span>
        <span aria-hidden="true" className="barcode h-5 w-24" />
      </div>

      <div className="p-4 sm:p-5">
        <h1 id="fiche-resume" className="break-words !normal-case">
          {nomAffichage(candidat, "Candidat")}
        </h1>

        <div className="mt-3 flex flex-col gap-3 sm:flex-row sm:items-center">
          {verdict ? (
            <p
              className={`inline-flex w-fit shrink-0 items-center gap-2 whitespace-nowrap rounded-sm border-2 px-3 py-1 font-display text-h2 font-bold uppercase ${TAMPON[verdict]}`}
            >
              <Icon name={VERDICT_ICON[verdict]} size={24} strokeWidth={2.5} />
              <span className="font-sans text-micro font-medium normal-case tracking-normal opacity-80">
                Suggestion du moteur de règles
              </span>
              {VERDICT_LABEL[verdict]}
            </p>
          ) : (
            <p className="inline-flex w-fit items-center gap-2 rounded-sm border-2 border-dashed border-line-strong px-3 py-1 font-display text-h3 font-semibold uppercase text-ink-soft">
              {candidat.etat_traitement === "en_cours" ? "Analyse en cours" : "Pas de verdict"}
            </p>
          )}
          {candidat.motif_principal && (
            <p className={`max-w-prose text-body ${classeMotif(candidat.verdict)}`} data-testid="motif-principal">
              <span className="font-semibold">Motif principal : </span>
              {candidat.motif_principal}
            </p>
          )}
        </div>

        {manuel && (
          <Callout tone="warn" role="status" className="mt-4">
            Ce CV n&apos;a pas pu être analysé automatiquement (fichier probablement scanné ou sans
            texte exploitable). À traiter manuellement : aucun verdict n&apos;est proposé.
          </Callout>
        )}

        {candidat.etat_traitement === "erreur" && (
          <Callout tone="danger" className="mt-4">
            Le traitement de ce CV a échoué. Aucun verdict n&apos;est disponible.
          </Callout>
        )}

        {!manuel && verdict && (
          <div className="mt-5 grid gap-5 md:grid-cols-2">
            <div>
              <h2 className="flex items-center gap-2 text-h3 text-ok">
                <Icon name="check" /> Points forts
              </h2>
              {forces.length === 0 ? (
                <p className="mt-2 text-small text-ink-soft">Aucun critère clairement rempli.</p>
              ) : (
                <ul className="mt-2 space-y-1.5 text-body">
                  {forces.map((p, i) => (
                    <li key={i} className="flex gap-2">
                      <span aria-hidden="true" className="mt-2.5 h-1.5 w-1.5 shrink-0 rounded-full bg-ok" />
                      {p.texte}
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <div>
              <h2 className="flex items-center gap-2 text-h3 text-warn">
                <Icon name="alert" /> Points de vigilance
              </h2>
              {vigilances.length === 0 ? (
                <p className="mt-2 text-small text-ink-soft">Aucun point de vigilance.</p>
              ) : (
                <ul className="mt-2 space-y-1.5 text-body">
                  {vigilances.map((p, i) => (
                    <li key={i} className="flex gap-2">
                      <span aria-hidden="true" className="mt-2.5 h-1.5 w-1.5 shrink-0 rounded-full bg-warn" />
                      <span>
                        {p.texte}
                        {p.detail && <span className="text-ink-mute"> ({p.detail})</span>}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        )}

        <p className="mt-5 border-t border-line pt-3 text-small italic text-ink-mute">{MENTION_AIDE_DECISION}</p>
      </div>
    </section>
  );
}
