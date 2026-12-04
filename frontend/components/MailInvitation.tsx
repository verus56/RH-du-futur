"use client";

// Mail d'invitation au pré-entretien : brouillon créé à la sélection pour entretien (avec le lien).
// Même principe que le refus : texte modifiable, puis envoi simulé confirmé par le recruteur.
// Rien n'est envoyé sans clic explicite, et aucune décision n'est enregistrée.

import { useEffect, useState } from "react";
import { ApiError, envoyerMessage, modifierMessage } from "@/lib/api";
import { MAIL_INVITATION } from "@/lib/kanbanTexts";
import type { CandidatDetail, MessageSortie } from "@/lib/types";
import { dateCourte } from "./ficheUtils";
import { Badge } from "./ui/Badge";
import { Button } from "./ui/Button";
import { InlineFeedback } from "./ui/Callout";

const ENVOYE = "envoyé (simulé)";

function dernierEnvoi(messages: MessageSortie[]): MessageSortie | null {
  const envoyes = messages.filter((m) => m.type_decision === "inviter" && m.statut === ENVOYE);
  return envoyes.reduce<MessageSortie | null>(
    (plusRecent, m) => (!plusRecent || (m.date_envoi ?? "") > (plusRecent.date_envoi ?? "") ? m : plusRecent),
    null,
  );
}

export default function MailInvitation({
  candidat,
  onChanged,
}: {
  candidat: CandidatDetail;
  onChanged?: () => void | Promise<void>;
}) {
  const messages = candidat.messages ?? [];
  const brouillon =
    messages.find((m) => m.type_decision === "inviter" && m.statut !== ENVOYE) ?? null;
  const envoye = dernierEnvoi(messages);

  const [texte, setTexte] = useState(brouillon?.contenu ?? "");
  const [occupe, setOccupe] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);

  useEffect(() => {
    setTexte(brouillon?.contenu ?? "");
    setErreur(null);
    // Un nouveau brouillon (identifiant différent) remplace le texte affiché.
  }, [brouillon?.id, brouillon?.contenu]);

  if (!brouillon && !envoye) return null;

  const modifie = brouillon !== null && texte.trim() !== brouillon.contenu.trim();

  async function enregistrer(): Promise<boolean> {
    if (!brouillon || !modifie) return true;
    await modifierMessage(candidat.id, brouillon.id, texte.trim());
    return true;
  }

  async function action(faire: () => Promise<unknown>) {
    setOccupe(true);
    setErreur(null);
    try {
      await faire();
      await onChanged?.();
    } catch (e) {
      setErreur(e instanceof ApiError ? e.message : MAIL_INVITATION.erreurReseau);
    } finally {
      setOccupe(false);
    }
  }

  return (
    <section aria-labelledby="mail-invitation-titre" data-testid="mail-invitation" className="space-y-2 border-t border-dashed border-line-strong pt-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id="mail-invitation-titre" className="text-small font-semibold text-ink">
          {MAIL_INVITATION.titre}
        </h3>
        {brouillon ? (
          <Badge tone="neutral" icon="edit">
            {MAIL_INVITATION.brouillon}
          </Badge>
        ) : (
          <Badge tone="ok" icon="check">
            {MAIL_INVITATION.envoyeBadge}
          </Badge>
        )}
      </div>

      {brouillon ? (
        <>
          <p className="text-micro text-ink-mute">{MAIL_INVITATION.aide}</p>
          <label htmlFor="mail-invitation-texte" className="sr-only">
            {MAIL_INVITATION.titre}
          </label>
          <textarea
            id="mail-invitation-texte"
            value={texte}
            onChange={(e) => setTexte(e.target.value)}
            rows={9}
            disabled={occupe}
            className="w-full rounded border border-line-strong bg-paper p-2 text-small text-ink"
          />
          <div className="flex flex-wrap gap-2">
            <Button
              variant="secondary"
              disabled={!modifie || occupe}
              onClick={() => void action(enregistrer)}
            >
              {MAIL_INVITATION.enregistrer}
            </Button>
            <Button
              variant="primary"
              icon="send"
              loading={occupe}
              disabled={occupe || texte.trim().length === 0}
              onClick={() =>
                void action(async () => {
                  await enregistrer();
                  await envoyerMessage(candidat.id, brouillon.id);
                })
              }
            >
              {MAIL_INVITATION.envoyer}
            </Button>
          </div>
          <InlineFeedback error={erreur} />
        </>
      ) : (
        envoye && (
          <details className="rounded border border-line bg-paper p-2">
            <summary className="cursor-pointer text-small font-medium text-ink">
              {MAIL_INVITATION.envoye(dateCourte(envoye.date_envoi ?? ""))}
            </summary>
            <p className="mt-2 whitespace-pre-line text-small text-ink-soft">{envoye.contenu}</p>
          </details>
        )
      )}
    </section>
  );
}
