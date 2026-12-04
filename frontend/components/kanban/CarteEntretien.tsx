"use client";

import { useEffect, useRef, useState } from "react";
import { ACTIONS, CARTES, CONFIRMATIONS, ERREURS, PRE_ENTRETIEN } from "@/lib/kanbanTexts";
import { dateCourte } from "../ficheUtils";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { InlineFeedback } from "../ui/Callout";
import CarteBase, { AU_DESSUS, nomCandidat, PastillesCommunes } from "./CarteBase";
import type { CarteProps } from "./types";

/** Carte de la colonne « Entretien à réaliser » : dates du lien, état du pré-entretien, copie du lien. */
export default function CarteEntretien({ candidat, occupe, onRetirer }: CarteProps) {
  const nom = nomCandidat(candidat);
  const enCours = candidat.pre_entretien === "en_cours";
  const [confirmation, setConfirmation] = useState(false);
  const [copie, setCopie] = useState(false);
  const [erreurCopie, setErreurCopie] = useState<string | null>(null);
  const minuteur = useRef<ReturnType<typeof setTimeout> | null>(null);
  const zoneConfirmation = useRef<HTMLDivElement>(null);
  const zoneActions = useRef<HTMLDivElement>(null);
  const restaurer = useRef(false);

  useEffect(
    () => () => {
      if (minuteur.current) clearTimeout(minuteur.current);
    },
    [],
  );
  useEffect(() => {
    if (confirmation) zoneConfirmation.current?.querySelector("button")?.focus();
    else if (restaurer.current) {
      restaurer.current = false;
      const boutons = zoneActions.current?.querySelectorAll("button");
      boutons?.[boutons.length - 1]?.focus();
    }
  }, [confirmation]);

  const chemin = candidat.lien_pre_entretien ?? null;
  const expire = candidat.lien_expire_le ? new Date(candidat.lien_expire_le).getTime() < Date.now() : false;
  const copiable = Boolean(chemin) && !expire;

  async function copier() {
    if (!chemin) return;
    setErreurCopie(null);
    try {
      await navigator.clipboard.writeText(`${window.location.origin}${chemin}`);
      setCopie(true);
      if (minuteur.current) clearTimeout(minuteur.current);
      minuteur.current = setTimeout(() => setCopie(false), 2000);
    } catch {
      setErreurCopie(ERREURS.copie);
    }
  }

  function retirer() {
    if (enCours && !confirmation) {
      setConfirmation(true);
      return;
    }
    setConfirmation(false);
    onRetirer?.(candidat, enCours ? true : undefined);
  }

  return (
    <CarteBase
      candidat={candidat}
      testId="carte-entretien"
      barre="border-l-info"
      actions={
        <>
          {confirmation && (
            <p role="alert" className="text-small font-medium text-warn" data-testid="confirmation-retrait">
              {CONFIRMATIONS.retirerEntretienCommence}
            </p>
          )}
          <div ref={zoneActions} className="flex flex-wrap gap-2">
            <Button
              size="sm"
              icon={copie ? "check" : "copy"}
              className={AU_DESSUS}
              disabled={!copiable}
              aria-label={`${ACTIONS.copierLien} de ${nom}`}
              onClick={() => void copier()}
            >
              {copie ? ACTIONS.lienCopie : ACTIONS.copierLien}
            </Button>
            {confirmation ? (
              <div
                ref={zoneConfirmation}
                className="flex flex-wrap gap-2"
                onKeyDown={(e) => {
                  if (e.key === "Escape") {
                    e.stopPropagation();
                    setConfirmation(false);
                    restaurer.current = true;
                  }
                }}
              >
                <Button
                  size="sm"
                  variant="danger"
                  className={AU_DESSUS}
                  disabled={occupe}
                  loading={occupe}
                  aria-label={`${ACTIONS.confirmer} : ${ACTIONS.retirer} ${nom}`}
                  onClick={retirer}
                >
                  {ACTIONS.confirmer}
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  className={AU_DESSUS}
                  aria-label={`${ACTIONS.annuler} : ne pas retirer ${nom}`}
                  onClick={() => setConfirmation(false)}
                >
                  {ACTIONS.annuler}
                </Button>
              </div>
            ) : (
              <Button
                size="sm"
                variant="danger"
                icon="close"
                className={AU_DESSUS}
                disabled={occupe}
                loading={occupe}
                aria-label={`${ACTIONS.retirer} : ${nom}`}
                onClick={retirer}
              >
                {ACTIONS.retirer}
              </Button>
            )}
          </div>
          <div aria-live="polite" className="sr-only">
            {copie ? ACTIONS.lienCopie : ""}
          </div>
          <InlineFeedback error={erreurCopie} />
        </>
      }
    >
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge tone={enCours ? "info" : "neutral"} icon={enCours ? "mic" : "clock"}>
          {PRE_ENTRETIEN[enCours ? "en_cours" : "non_commence"]}
        </Badge>
        {expire && (
          <Badge tone="warn" icon="clock">
            {CARTES.lienExpire}
          </Badge>
        )}
        <PastillesCommunes c={candidat} />
      </div>
      <dl className="grid grid-cols-[auto_1fr] gap-x-2 gap-y-0.5 text-small">
        {candidat.invitation_le && (
          <>
            <dt className="text-ink-mute">{CARTES.invitationLe}</dt>
            <dd className="font-mono text-ink-soft">{dateCourte(candidat.invitation_le)}</dd>
          </>
        )}
        {candidat.lien_expire_le && (
          <>
            <dt className="text-ink-mute">{CARTES.lienExpireLe}</dt>
            <dd className="font-mono text-ink-soft">{dateCourte(candidat.lien_expire_le)}</dd>
          </>
        )}
      </dl>
      {!chemin && !expire && <p className="text-small text-ink-mute">{CARTES.lienIndisponible}</p>}
    </CarteBase>
  );
}


