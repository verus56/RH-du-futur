"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { listerOffres } from "@/lib/api";
import type { OffreResume } from "@/lib/types";
import { Badge } from "@/components/ui/Badge";
import OffreTitreForm from "@/components/OffreTitreForm";
import { Button, LinkButton } from "@/components/ui/Button";
import { Callout } from "@/components/ui/Callout";
import { Label, RefCode, refOffre } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import Icon from "@/components/ui/Icon";
import { LoadingAnnouncer, Skeleton } from "@/components/ui/Skeleton";

export default function HomePage() {
  const [offres, setOffres] = useState<OffreResume[] | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  const [edition, setEdition] = useState<string | null>(null);

  useEffect(() => {
    listerOffres()
      .then(setOffres)
      .catch(() =>
        setErreur("Impossible de charger les offres. Vérifiez que le service est disponible."),
      );
  }, []);

  return (
    <section aria-labelledby="titre-offres">
      <div className="flex flex-col gap-4 border-b-2 border-ink pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <Label>Bordereau des offres</Label>
          <h1 id="titre-offres" className="mt-1">
            Offres en cours de tri
          </h1>
          <p className="mt-2 max-w-prose text-ink-soft">
            Chaque offre ouvre un quai : les CV y sont lus un à un, classés avec leurs preuves, puis
            c&apos;est vous qui décidez.
          </p>
        </div>
        <LinkButton href="/offres" variant="primary" icon="plus">
          Nouvelle offre
        </LinkButton>
      </div>

      <div className="mt-6" aria-live="polite">
        {erreur && <Callout tone="danger">{erreur}</Callout>}

        {!erreur && offres === null && (
          <>
            <LoadingAnnouncer>Chargement des offres…</LoadingAnnouncer>
            <ul aria-hidden="true" className="space-y-3">
              {[0, 1, 2].map((i) => (
                <li key={i} className="rounded-lg border border-line bg-surface p-4">
                  <Skeleton className="h-3 w-20" />
                  <Skeleton className="mt-3 h-5 w-1/2" />
                </li>
              ))}
            </ul>
          </>
        )}

        {offres !== null && offres.length === 0 && (
          <EmptyState
            title="Aucune offre pour le moment"
            action={
              <LinkButton href="/offres" variant="primary" icon="plus">
                Créer la première offre
              </LinkButton>
            }
          >
            Collez le texte d&apos;une annonce : les critères sont extraits, vous les relisez, puis vous
            pouvez déposer les CV.
          </EmptyState>
        )}

        {offres !== null && offres.length > 0 && (
          <ul className="space-y-3">
            {offres.map((o) => (
              <li key={o.id}>
                <div className="group relative grid gap-x-6 gap-y-2 rounded-lg border border-line bg-surface p-4 shadow-label transition-[transform,box-shadow] duration-150 focus-within:shadow-lift hover:-translate-y-0.5 hover:shadow-lift sm:grid-cols-[1fr_auto] sm:items-center">
                  <div className="min-w-0">
                    <span className="flex items-center gap-2">
                      <RefCode>{o.reference || refOffre(o.id)}</RefCode>
                      <span className="text-micro text-ink-mute">
                        {new Date(o.cree_le).toLocaleDateString("fr-FR")}
                      </span>
                    </span>
                    {edition === o.id ? (
                      <OffreTitreForm
                        offre={o}
                        idPrefix="liste"
                        onSaved={(maj) => {
                          setOffres((l) =>
                            (l ?? []).map((x) =>
                              x.id === o.id ? { ...x, titre: maj.titre, reference: maj.reference } : x,
                            ),
                          );
                          setEdition(null);
                        }}
                        onCancel={() => setEdition(null)}
                      />
                    ) : (
                      <div className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-1">
                        <Link
                          href={`/offres/${o.id}`}
                          className="font-display text-h3 font-semibold uppercase text-ink no-underline after:absolute after:inset-0 after:content-['']"
                        >
                          {o.titre ?? o.reference ?? "Offre sans titre"}
                        </Link>
                        <Button
                          size="sm"
                          variant="ghost"
                          icon="edit"
                          className="relative z-10"
                          onClick={() => setEdition(o.id)}
                        >
                          Modifier le titre
                          <span className="sr-only"> de l&apos;offre {o.titre ?? ""}</span>
                        </Button>
                      </div>
                    )}
                  </div>
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="text-small text-ink-soft">
                      {o.nb_criteres} critère{o.nb_criteres > 1 ? "s" : ""}
                    </span>
                    {o.criteres_valides ? (
                      <Badge tone="ok" icon="check">
                        Critères validés
                      </Badge>
                    ) : (
                      <Badge tone="warn" icon="alert">
                        Critères à valider
                      </Badge>
                    )}
                    <Icon
                      name="chevron"
                      size={20}
                      className="text-ink-mute transition-transform duration-150 group-hover:translate-x-0.5"
                    />
                  </span>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
