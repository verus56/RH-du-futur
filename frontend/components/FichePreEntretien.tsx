"use client";

import { useState } from "react";
import { ACTIONS, CONFIRMATIONS, nomAffichage, PRE_ENTRETIEN } from "@/lib/kanbanTexts";
import type { CandidatDetail } from "@/lib/types";
import { dateCourte } from "./ficheUtils";
import MailInvitation from "./MailInvitation";
import { Badge } from "./ui/Badge";
import { Button, LinkButton } from "./ui/Button";
import { InlineFeedback } from "./ui/Callout";
import { RefCode } from "./ui/Card";
import type { PreEntretien } from "./usePreEntretien";

function pointeVersLocalhost(url: string): boolean {
  try {
    const h = new URL(url).hostname;
    return h === "localhost" || h === "127.0.0.1" || h === "::1" || h === "[::1]";
  } catch {
    return false;
  }
}

/**
 * Bloc d'entretien de la fiche. Depuis le tri, une seule action : « Sélectionner pour entretien », qui crée
 * le lien du pré-entretien. Une fois sélectionné : lien, expiration, état, copie, ouverture et retrait
 * (mêmes règles que la carte du tableau).
 */
export default function FichePreEntretien({
  candidat,
  pre,
  onChanged,
}: {
  candidat: CandidatDetail;
  pre: PreEntretien;
  onChanged?: () => void | Promise<void>;
}) {
  const colonne = candidat.colonne ?? "tri";
  const lien = pre.lien;
  const cloture = pre.etat === "cloture";
  const enCours = pre.etat === "en_cours";
  const analyseEnCours = candidat.etat_traitement === "en_cours";
  const selectionne = colonne === "entretien" || Boolean(candidat.lien_pre_entretien) || (colonne === "decision" && cloture);
  const expire = candidat.lien_expire_le ? new Date(candidat.lien_expire_le).getTime() < Date.now() : false;
  const nom = nomAffichage(candidat, "ce candidat");

  if (!selectionne && colonne !== "tri") return null; // refusé depuis le tri : pas de sélection possible

  return (
    <section
      aria-labelledby="fiche-pre-entretien"
      data-testid="fiche-pre-entretien"
      className="rounded-lg border-2 border-ink bg-surface shadow-label"
    >
      <div className="flex items-center justify-between gap-2 border-b-2 border-dashed border-line-strong px-4 py-2.5">
        <h2 id="fiche-pre-entretien" className="text-h3">
          Pré-entretien candidat
        </h2>
        {selectionne && (
          <Badge tone={cloture ? "ok" : enCours ? "info" : "neutral"} icon={cloture ? "check" : enCours ? "mic" : "clock"}>
            {PRE_ENTRETIEN[pre.etat]}
          </Badge>
        )}
      </div>

      <div className="space-y-3 p-4 text-small">
        {!selectionne ? (
          <div data-testid="selection-entretien" className="space-y-2">
            <p className="text-ink-soft">
              Sélectionner ce candidat pour un entretien crée le lien du pré-entretien et le place dans la colonne
              « Entretien à réaliser ».
            </p>
            {candidat.verdict === "non_retenu" && (
              <p className="text-ink-mute">
                Le verdict « Non retenu » est une suggestion du moteur de règles : la sélection reste possible, la
                décision vous appartient.
              </p>
            )}
            <Button
              variant="primary"
              icon="link"
              className="w-full"
              loading={pre.occupe}
              disabled={pre.occupe || analyseEnCours}
              aria-describedby={analyseEnCours ? "selection-indispo" : undefined}
              onClick={pre.selectionner}
            >
              {ACTIONS.selectionner}
            </Button>
            {analyseEnCours && (
              <p id="selection-indispo" className="text-ink-mute">
                Indisponible tant que l&apos;analyse du CV est en cours.
              </p>
            )}
          </div>
        ) : (
          <>
            {candidat.selection_entretien_le && (
              <p className="text-ink-mute">
                Sélectionné le <RefCode>{dateCourte(candidat.selection_entretien_le)}</RefCode>.
              </p>
            )}
            {lien ? (
              <div data-testid="lien-invitation" className="space-y-2">
                <div>
                  <label htmlFor="lien-pre-entretien" className="mb-1 block font-medium text-ink">
                    Lien du pré-entretien
                  </label>
                  <input
                    id="lien-pre-entretien"
                    readOnly
                    value={lien.url}
                    onFocus={(e) => e.currentTarget.select()}
                    className="min-h-touch w-full rounded border border-line-strong bg-sunken px-2 font-mono text-micro tracking-normal text-ink"
                  />
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button
                    icon={pre.copie ? "check" : "copy"}
                    onClick={() => void pre.copier()}
                    className="flex-1"
                  >
                    {pre.copie ? ACTIONS.lienCopie : ACTIONS.copierLien}
                  </Button>
                  <LinkButton external icon="external" href={lien.url} className="flex-1">
                    Ouvrir comme candidat
                  </LinkButton>
                </div>
                <div aria-live="polite" className="sr-only">
                  {pre.copie ? ACTIONS.lienCopie : ""}
                </div>
                {lien.expire_le && (
                  <p className="text-ink-mute">
                    {expire ? "Lien expiré le " : "Valable jusqu'au "}
                    <RefCode>{dateCourte(lien.expire_le)}</RefCode>.
                  </p>
                )}
                {pointeVersLocalhost(lien.url) && (
                  <p className="rounded border border-warn-line bg-warn-bg p-2 text-warn">
                    Ce lien pointe vers <code>localhost</code> : il ne s&apos;ouvrira que sur cet ordinateur. Pour un
                    téléphone, ouvrez cette fiche via l&apos;adresse IP du réseau local (voir le README).
                  </p>
                )}
              </div>
            ) : (
              <p className="text-ink-mute">Lien indisponible.</p>
            )}

            <MailInvitation candidat={candidat} onChanged={onChanged} />

            {pre.confirmation && (
              <p role="alert" className="font-medium text-warn" data-testid="confirmation-retrait">
                {CONFIRMATIONS.retirerEntretienCommence}
              </p>
            )}
            {cloture ? (
              <p className="text-ink-mute">L&apos;entretien est clôturé : le candidat ne peut plus être retiré de la sélection.</p>
            ) : pre.confirmation ? (
              <div
                className="flex flex-wrap gap-2"
                onKeyDown={(e) => {
                  if (e.key === "Escape") pre.annulerConfirmation();
                }}
              >
                <Button
                  variant="danger"
                  loading={pre.occupe}
                  disabled={pre.occupe}
                  aria-label={`${ACTIONS.confirmer} : ${ACTIONS.retirer} ${nom}`}
                  onClick={pre.retirer}
                >
                  {ACTIONS.confirmer}
                </Button>
                <Button variant="ghost" aria-label={`${ACTIONS.annuler} : ne pas retirer ${nom}`} onClick={pre.annulerConfirmation}>
                  {ACTIONS.annuler}
                </Button>
              </div>
            ) : (
              <Button
                variant="danger"
                icon="close"
                loading={pre.occupe}
                disabled={pre.occupe}
                aria-label={`${ACTIONS.retirer} : ${nom}`}
                onClick={pre.retirer}
              >
                {ACTIONS.retirer}
              </Button>
            )}
          </>
        )}

        <InlineFeedback error={pre.erreur} />
      </div>
    </section>
  );
}
