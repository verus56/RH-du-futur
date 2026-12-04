import type { CandidatDetail, ReponseStructuree } from "@/lib/types";
import { Badge } from "./ui/Badge";
import { Card } from "./ui/Card";
import { EmptyState } from "./ui/EmptyState";
import Icon from "./ui/Icon";

const CHAMPS: { id: string; label: string }[] = [
  { id: "disponibilite", label: "Disponibilité" },
  { id: "mobilite", label: "Mobilité" },
  { id: "pretentions_salariales", label: "Prétentions salariales" },
  { id: "permis_conduire", label: "Permis de conduire" },
  { id: "horaires_decales", label: "Horaires décalés" },
  { id: "niveau_anglais", label: "Niveau d'anglais" },
];

const LIBELLE_QUESTION: Record<string, string> = Object.fromEntries(CHAMPS.map((c) => [c.id, c.label]));

function formaterValeur(r: ReponseStructuree): string {
  if (r.champ_type === "non_precisee" || r.valeur === null || r.valeur === "") return "Non précisé";
  if (typeof r.valeur === "boolean") return r.valeur ? "Oui" : "Non";
  if (r.champ_type === "booleen") {
    const v = String(r.valeur).toLowerCase();
    if (["true", "oui", "1"].includes(v)) return "Oui";
    if (["false", "non", "0"].includes(v)) return "Non";
  }
  return String(r.valeur);
}

/** Réponses structurées du pré-entretien, échanges complets, ou « Pré-entretien non passé » (8.5). */
export default function FicheEntretien({ candidat }: { candidat: CandidatDetail }) {
  const aucun = candidat.echanges.length === 0;
  const reponses = candidat.reponses_structurees ?? [];
  const parId = new Map(reponses.map((r) => [r.question_id, r]));

  return (
    <Card as="section" aria-labelledby="fiche-entretien" className="p-4 sm:p-5">
      <details className="group">
        <summary className="flex min-h-touch cursor-pointer list-none flex-wrap items-center justify-between gap-2 [&::-webkit-details-marker]:hidden">
          <h2 id="fiche-entretien">Pré-entretien</h2>
          <span className="flex items-center gap-2">
        {candidat.etat_pre_entretien === "termine" && (
          <Badge tone="ok" icon="check">
            Terminé
          </Badge>
        )}
        {candidat.etat_pre_entretien === "en_cours" && (
          <Badge tone="warn" icon="mic">
            En cours
          </Badge>
        )}
            <Icon name="down" className="transition-transform duration-150 group-open:rotate-180" />
          </span>
        </summary>

      {aucun ? (
        <div className="mt-3">
          <EmptyState compact icon="mic" title="Pré-entretien non passé">
            Les réponses du candidat apparaîtront ici dès qu&apos;il aura commencé.
          </EmptyState>
        </div>
      ) : (
        <>
          <dl className="mt-4 grid gap-3 sm:grid-cols-2" data-testid="reponses-structurees">
            {CHAMPS.map((c) => {
              const r = parId.get(c.id);
              return (
                <div key={c.id} className="rounded border border-line bg-paper p-3">
                  <dt className="text-micro font-semibold uppercase text-ink-mute">{c.label}</dt>
                  <dd className="mt-1">
                    {r ? (
                      <>
                        <span className="font-display text-h3 font-semibold">{formaterValeur(r)}</span>
                        {r.citation && (
                          <span className="mt-1 flex items-start gap-1.5 text-small italic text-ink-soft">
                            <Icon name="quote" size={14} className="mt-1" />
                            <span className="break-words">{r.citation}</span>
                          </span>
                        )}
                      </>
                    ) : (
                      <span className="text-small text-ink-mute">Pas encore de réponse</span>
                    )}
                  </dd>
                </div>
              );
            })}
          </dl>

          <details className="group mt-4 rounded border border-line">
            <summary className="flex min-h-touch cursor-pointer list-none items-center justify-between gap-2 px-3 text-small font-medium [&::-webkit-details-marker]:hidden">
              Échanges complets ({candidat.echanges.length})
              <Icon name="down" className="transition-transform duration-150 group-open:rotate-180" />
            </summary>
            <ul className="space-y-2 border-t border-line p-3 text-small">
              {candidat.echanges.map((e, i) => (
                <li key={i} className="rounded border border-line bg-paper p-2">
                  <p className="text-micro uppercase text-ink-mute">
                    {LIBELLE_QUESTION[e.question_id] ?? "Question personnalisée"} ·{" "}
                    {e.input_mode === "voice" ? "voix" : "texte"}
                    {e.langue_detectee ? ` · ${e.langue_detectee}` : ""}
                  </p>
                  <p className="mt-1 whitespace-pre-wrap break-words">{e.transcript}</p>
                </li>
              ))}
            </ul>
          </details>
        </>
      )}
      </details>
    </Card>
  );
}
