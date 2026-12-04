"use client";

import { useEffect, useRef, useState } from "react";
import type { CandidatDetail } from "@/lib/types";
import { localiserCitation } from "./ficheUtils";
import { Card } from "./ui/Card";
import Icon from "./ui/Icon";
import { Tabs } from "./ui/Tabs";

export type OngletTexte = "anonymise" | "original";

interface Props {
  candidat: CandidatDetail;
  onglet: OngletTexte;
  onOnglet: (o: OngletTexte) => void;
  citationActive: string | null;
}

/** Texte anonymisé (avec surlignage de la citation) ou texte original (sans surlignage). */
export default function FicheTexte({ candidat, onglet, onOnglet, citationActive }: Props) {
  const markRef = useRef<HTMLElement | null>(null);
  // Replié par défaut ; une citation cliquée dans « Critères et preuves » l'ouvre pour montrer l'extrait.
  const [ouvert, setOuvert] = useState(false);
  const segments =
    onglet === "anonymise" ? localiserCitation(candidat.texte_anonymise, citationActive) : null;

  useEffect(() => {
    if (citationActive) setOuvert(true);
  }, [citationActive]);

  useEffect(() => {
    if (ouvert && segments && markRef.current) {
      const reduit = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      markRef.current.scrollIntoView({ behavior: reduit ? "auto" : "smooth", block: "center" });
    }
  }, [ouvert, segments, citationActive, onglet]);

  return (
    <Card as="section" aria-labelledby="fiche-texte" className="p-4 sm:p-5">
      <details className="group" open={ouvert} onToggle={(e) => setOuvert(e.currentTarget.open)}>
        <summary className="flex min-h-touch cursor-pointer list-none items-center justify-between gap-2 [&::-webkit-details-marker]:hidden">
          <h2 id="fiche-texte">Texte du CV</h2>
          <Icon name="down" className="transition-transform duration-150 group-open:rotate-180" />
        </summary>
      <div className="mt-3">
      
      <Tabs
        idBase="texte-cv"
        label="Version du texte du CV"
        value={onglet}
        onChange={onOnglet}
        tabs={[
          { id: "anonymise", label: "Texte anonymisé" },
          { id: "original", label: "Texte original" },
        ]}
      >
        <div className="max-h-[28rem] overflow-y-auto whitespace-pre-wrap break-words p-4 text-small leading-7">
          {onglet === "original" ? (
            candidat.texte_original || <span className="text-ink-mute">Texte vide.</span>
          ) : segments ? (
            <>
              {segments.avant}
              <mark ref={markRef}>{segments.extrait}</mark>
              {segments.apres}
            </>
          ) : (
            <>{candidat.texte_anonymise || <span className="text-ink-mute">Texte vide.</span>}</>
          )}
        </div>
      </Tabs>
      {onglet === "anonymise" && citationActive && !segments && (
        <p role="status" className="mt-2 text-small font-medium text-warn">
          Extrait introuvable dans le texte anonymisé (il peut figurer dans le texte original).
        </p>
      )}
      </div>
      </details>
    </Card>
  );
}
