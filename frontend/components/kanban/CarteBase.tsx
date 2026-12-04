import Link from "next/link";
import type { ReactNode } from "react";
import { CARTES, nomAffichage } from "@/lib/kanbanTexts";
import type { CandidatResume } from "@/lib/types";
import { Badge } from "../ui/Badge";
import { RefCode, refCandidat } from "../ui/Card";
import Icon, { Spinner } from "../ui/Icon";

export const nomCandidat = (c: CandidatResume) => nomAffichage(c);

/** Alertes hors « réponse en retard » (comptée à part dans nb_alertes). */
export const alertesHorsRetard = (c: CandidatResume) => Math.max(0, c.nb_alertes - (c.reponse_en_retard ? 1 : 0));

/** Classe de relief pour les boutons : au-dessus du lien étiré qui rend toute la carte cliquable. */
export const AU_DESSUS = "relative z-10";

/** Pastilles d'état de traitement et d'alertes communes aux trois cartes. */
export function PastillesCommunes({ c }: { c: CandidatResume }) {
  const alertes = alertesHorsRetard(c);
  return (
    <>
      {c.etat_traitement === "en_cours" && (
        <span role="status" className="inline-flex items-center gap-2 text-small font-medium text-info">
          <Spinner /> {CARTES.analyseEnCours}
        </span>
      )}
      {c.etat_traitement === "a_traiter_manuellement" && (
        <Badge tone="warn" icon="file">
          {CARTES.aTraiterManuellement}
        </Badge>
      )}
      {c.etat_traitement === "erreur" && (
        <Badge tone="danger" icon="alert">
          {CARTES.erreurTraitement}
        </Badge>
      )}
      {alertes > 0 && (
        <Badge tone="danger" icon="shield" className="border-2">
          {CARTES.alerte(alertes)}
        </Badge>
      )}
      {c.reponse_en_retard && (
        <Badge tone="warn" icon="clock">
          {CARTES.reponseEnRetard}
        </Badge>
      )}
    </>
  );
}

/**
 * Étiquette d'expédition : bande de marquage si alertes, référence mono, titre-lien étiré sur toute
 * la carte (ouvre la Fiche_Synthèse), contenu, ligne de déchirure puis actions.
 */
export default function CarteBase({
  candidat,
  barre,
  testId,
  children,
  actions,
}: {
  candidat: CandidatResume;
  /** Classe de couleur de la barre latérale (border-l-…). */
  barre: string;
  testId: string;
  children: ReactNode;
  actions?: ReactNode;
}) {
  const nom = nomCandidat(candidat);
  const alertes = alertesHorsRetard(candidat) > 0;
  return (
    <li
      data-testid={testId}
      data-candidat={candidat.id}
      className={`relative animate-rise overflow-hidden rounded-lg motion-reduce:animate-none border border-l-[6px] border-line bg-surface shadow-label ${barre}`}
    >
      {alertes && <div aria-hidden="true" className="hazard h-1.5" />}
      <div className="p-2.5">
        <div className="flex items-center justify-between gap-3">
          <RefCode>{refCandidat(candidat.id)}</RefCode>
          <span aria-hidden="true" className="barcode h-4 w-14" />
        </div>
        <Link
          href={`/candidats/${candidat.id}`}
          className="mt-1.5 flex items-start justify-between gap-2 rounded text-ink no-underline hover:underline after:absolute after:inset-0 after:content-['']"
        >
          <span className="min-w-0 break-words font-medium leading-5">
            {nom}
            <span className="sr-only"> : ouvrir la fiche</span>
          </span>
          <Icon name="chevron" size={18} className="mt-0.5 text-ink-mute" />
        </Link>
        <div className="mt-1.5 space-y-1.5">{children}</div>
      </div>
      {actions && (
        <>
          <div className="tear mx-3" aria-hidden="true" />
          <div className="space-y-1.5 p-2.5">{actions}</div>
        </>
      )}
    </li>
  );
}
