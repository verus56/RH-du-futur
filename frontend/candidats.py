"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { listerOffres } from "@/lib/api";
import type { OffreResume } from "@/lib/types";

export default function HomePage() {
  const [offres, setOffres] = useState<OffreResume[] | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);

  useEffect(() => {
    listerOffres()
      .then(setOffres)
      .catch(() =>
        setErreur("Impossible de charger les offres. Vérifiez que le service est disponible."),
      );
  }, []);

  return (
    <section>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <h1 className="text-2xl font-semibold">Offres</h1>
        <Link
          href="/offres"
          className="rounded bg-blue-600 px-4 py-2 text-center text-white hover:bg-blue-700"
        >
          Créer une offre
        </Link>
      </div>
      <p className="mt-2 text-gray-600">
        Aide au recrutement : pré-entretien assisté par IA, décision toujours humaine.
      </p>

      {erreur && (
        <p role="alert" className="mt-4 rounded border border-red-300 bg-red-50 p-3 text-red-800">
          {erreur}
        </p>
      )}
      {!erreur && offres === null && (
        <p className="mt-4 text-gray-600" aria-live="polite">
          Chargement…
        </p>
      )}
      {offres !== null && offres.length === 0 && (
        <p className="mt-4 text-gray-600">Aucune offre pour le moment.</p>
      )}
      {offres !== null && offres.length > 0 && (
        <ul className="mt-4 divide-y rounded border bg-white">
          {offres.map((o) => (
            <li key={o.id}>
              <Link
                href={`/offres/${o.id}`}
                className="flex flex-col gap-1 p-4 hover:bg-gray-50 sm:flex-row sm:items-center sm:justify-between"
              >
                <span className="font-medium">{o.titre ?? "Offre sans titre"}</span>
                <span className="text-sm text-gray-600">
                  {new Date(o.cree_le).toLocaleDateString("fr-FR")} · {o.nb_criteres} critère
                  {o.nb_criteres > 1 ? "s" : ""} ·{" "}
                  {o.criteres_valides ? "critères validés" : "critères à valider"}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
