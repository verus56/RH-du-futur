import { categorieEcartee, libelleDonneesEcartees, regrouperAlertes } from "@/lib/alertes";
import type { Alerte } from "@/lib/types";
import { Callout } from "./ui/Callout";
import Icon from "./ui/Icon";

/** Liste des alertes ; l'injection est mise en évidence avec l'extrait suspect (13.2). */
export default function FicheAlertes({ alertes }: { alertes: Alerte[] }) {
  const { prioritaires: tri } = regrouperAlertes(alertes);
  if (tri.length === 0) return null;
  return (
    <section aria-label="Alertes" className="space-y-3">
      {tri.map((a, i) =>
        a.type === "injection" ? (
          <div
            key={i}
            role="alert"
            className="overflow-hidden rounded-lg border-2 border-ink bg-danger-bg shadow-lift"
          >
            <div className="hazard h-2" aria-hidden="true" />
            <div className="flex gap-3 p-4">
              <span className="grid h-11 w-11 shrink-0 place-items-center rounded border-2 border-danger bg-surface text-danger">
                <Icon name="shield" size={24} />
              </span>
              <div className="min-w-0 text-danger">
                <p className="font-display text-h2 font-bold uppercase leading-7">
                  Tentative d&apos;injection détectée
                </p>
                <p className="mt-1 text-body font-medium">
                  Ce CV contient un passage qui ressemble à une instruction adressée à l&apos;IA. Relisez le
                  CV avec prudence et ne vous fiez pas au seul verdict.
                </p>
                <p className="mt-1 text-small">{a.message}</p>
                {a.extrait && (
                  <blockquote className="mt-2 break-words rounded-sm border-l-4 border-danger bg-surface p-2 font-mono text-small text-ink">
                    {a.extrait}
                  </blockquote>
                )}
              </div>
            </div>
          </div>
        ) : (
          <Callout key={i} tone="warn">
            <span className="font-medium">{a.message}</span>
            {a.extrait && <span className="mt-1 block break-words font-mono text-micro tracking-normal">{a.extrait}</span>}
          </Callout>
        ),
      )}
    </section>
  );
}

/**
 * Encart compact des données du CV écartées (citation non vérifiable), sous le résumé de la fiche.
 * Le détail est dans un <details> natif (accessible au clavier et aux lecteurs d'écran).
 */
export function FicheDonneesEcartees({ alertes }: { alertes: Alerte[] }) {
  const { ecartees } = regrouperAlertes(alertes);
  if (ecartees.length === 0) return null;
  return (
    <Callout tone="warn" data-testid="donnees-ecartees">
      <p className="font-medium">{libelleDonneesEcartees(ecartees.length)}</p>
      <details className="mt-1">
        <summary className="min-h-touch cursor-pointer py-2 text-small font-medium underline">
          Voir le détail
        </summary>
        <ul className="list-disc space-y-1 pl-5">
          {ecartees.map((a, i) => (
            <li key={i} className="break-words">
              {categorieEcartee(a)}
              {a.extrait ? <> : <span className="font-mono text-micro">{a.extrait}</span></> : null}
            </li>
          ))}
        </ul>
      </details>
    </Callout>
  );
}
