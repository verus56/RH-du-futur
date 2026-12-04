import type { CandidatDetail, StatutCritere } from "@/lib/types";
import { STATUT_ICON, STATUT_LABEL, STATUT_TONE } from "./ficheUtils";
import { Badge } from "./ui/Badge";
import { Card } from "./ui/Card";
import Icon from "./ui/Icon";

interface Props {
  candidat: CandidatDetail;
  citationActive: string | null;
  onCiter: (citation: string) => void;
}

// Ordre d'attention : ce qui demande un œil humain d'abord.
const ORDRE: Record<StatutCritere, number> = { non_rempli: 0, partiel: 1, inconnu: 2, rempli: 3 };

const BARRE: Record<StatutCritere, string> = {
  rempli: "border-l-ok",
  partiel: "border-l-warn",
  non_rempli: "border-l-danger",
  inconnu: "border-l-neutral",
};

/** Critères : statut, source, citation cliquable (surlignée dans le CV), explication (8.2, 3.6). */
export default function FicheCriteres({ candidat, citationActive, onCiter }: Props) {
  const lignes = [...candidat.statuts_criteres].sort((a, b) => ORDRE[a.statut] - ORDRE[b.statut]);
  return (
    <Card as="section" aria-labelledby="fiche-criteres" className="p-4 sm:p-5">
      <details className="group">
        <summary className="flex min-h-touch cursor-pointer list-none items-center justify-between gap-2 [&::-webkit-details-marker]:hidden">
          <h2 id="fiche-criteres">Critères et preuves</h2>
          <Icon name="down" className="transition-transform duration-150 group-open:rotate-180" />
        </summary>
      <p className="mt-1 text-small text-ink-mute">
        Triés par besoin d&apos;attention. Cliquez une citation pour la retrouver dans le CV.
      </p>
      {lignes.length === 0 ? (
        <p className="mt-3 text-small text-ink-soft">Aucun statut de critère disponible.</p>
      ) : (
        <ul className="mt-4 space-y-3">
          {lignes.map((s) => (
            <li
              key={s.critere_id}
              className={`rounded border border-l-[6px] border-line bg-paper p-3 ${BARRE[s.statut]}`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-semibold">{candidat.criteres[s.critere_id] ?? "Critère supprimé"}</p>
                <span className="flex items-center gap-1.5">
                  <Badge tone={STATUT_TONE[s.statut]} icon={STATUT_ICON[s.statut]}>
                    {STATUT_LABEL[s.statut]}
                  </Badge>
                  <Badge tone="neutral">{s.source === "calcule" ? "Calculé" : "IA"}</Badge>
                </span>
              </div>
              {s.citation ? (
                <button
                  type="button"
                  onClick={() => onCiter(s.citation as string)}
                  aria-pressed={citationActive === s.citation}
                  title="Voir l'extrait dans le texte anonymisé"
                  className={`mt-2 flex min-h-touch w-full items-start gap-2 rounded border-l-4 border-ink px-3 py-2 text-left text-small italic transition-colors ${
                    citationActive === s.citation ? "bg-signal" : "bg-surface hover:bg-sunken"
                  }`}
                >
                  <Icon name="quote" size={16} className="mt-0.5 not-italic" />
                  <span className="break-words">« {s.citation} »</span>
                </button>
              ) : (
                <p className="mt-2 text-small text-ink-mute">Aucune citation dans le CV.</p>
              )}
              {s.explication && <p className="mt-2 text-small text-ink-soft">{s.explication}</p>}
            </li>
          ))}
        </ul>
      )}
      </details>
    </Card>
  );
}
