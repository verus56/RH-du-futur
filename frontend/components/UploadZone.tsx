"use client";

import { useRef, useState, type DragEvent } from "react";
import { ApiError, deposerCvs } from "@/lib/api";
import type { UploadResultat } from "@/lib/types";
import { Button } from "./ui/Button";
import { Callout } from "./ui/Callout";
import { Label } from "./ui/Card";
import Icon from "./ui/Icon";

interface Props {
  offreId: string;
  /** Appelé après un dépôt réussi (au moins une requête acceptée par le serveur). */
  onDepose: () => void;
}

const MSG_SCANNE =
  "Aucun texte extractible : ce fichier est probablement scanné. À traiter manuellement.";

export default function UploadZone({ offreId, onDepose }: Props) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [survol, setSurvol] = useState(false);
  const [envoi, setEnvoi] = useState(false);
  const [resultat, setResultat] = useState<UploadResultat | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);

  async function envoyer(liste: FileList | File[]) {
    const fichiers = Array.from(liste);
    if (fichiers.length === 0) return;
    setEnvoi(true);
    setErreur(null);
    setResultat(null);
    try {
      const res = await deposerCvs(offreId, fichiers);
      setResultat(res);
      onDepose();
    } catch (e) {
      if (e instanceof ApiError) {
        setErreur(
          e.status === 409
            ? "Les critères de l'offre doivent être validés avant de déposer des CV."
            : e.message,
        );
      } else {
        setErreur("Impossible de joindre le serveur. Vérifiez votre connexion et réessayez.");
      }
    } finally {
      setEnvoi(false);
      if (inputRef.current) inputRef.current.value = "";
    }
  }

  function onDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setSurvol(false);
    if (!envoi) void envoyer(e.dataTransfer.files);
  }

  const scannes = resultat?.acceptes.filter((a) => a.etat_traitement === "a_traiter_manuellement") ?? [];

  return (
    <section aria-labelledby="titre-upload">
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setSurvol(true);
        }}
        onDragLeave={() => setSurvol(false)}
        onDrop={onDrop}
        className={`flex flex-col gap-4 rounded-lg border-2 border-dashed p-4 transition-colors duration-150 sm:flex-row sm:items-center sm:justify-between sm:p-5 ${
          survol ? "border-ink bg-signal" : "border-line-strong bg-surface"
        }`}
      >
        <div className="flex items-start gap-3">
          <span
            className={`grid h-11 w-11 shrink-0 place-items-center rounded border-2 border-ink ${
              survol ? "bg-surface" : "bg-signal"
            }`}
          >
            <Icon name="upload" size={22} />
          </span>
          <div>
            <Label as="h2" id="titre-upload">
              Quai de réception
            </Label>
            <p className="mt-0.5 font-display text-h3 font-semibold uppercase leading-6">Déposer des CV</p>
            <p className="mt-1 text-small text-ink-soft">
              Glissez-déposez des CV ici (PDF ou DOCX, 5&nbsp;Mo maximum chacun), ou choisissez des fichiers.
              Plusieurs à la fois, c&apos;est prévu.
            </p>
          </div>
        </div>
        <div className="shrink-0">
          <Button
            variant="primary"
            icon="file"
            loading={envoi}
            onClick={() => inputRef.current?.click()}
            className="w-full sm:w-auto"
          >
            {envoi ? "Envoi en cours…" : "Choisir des fichiers"}
          </Button>
          <input
            id="champ-cv"
            ref={inputRef}
            type="file"
            multiple
            tabIndex={-1}
            aria-label="Choisir des fichiers CV"
            accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            disabled={envoi}
            className="sr-only"
            onChange={(e) => e.target.files && void envoyer(e.target.files)}
          />
        </div>
      </div>

      <div aria-live="polite" className="empty:hidden">
        {erreur && <Callout tone="danger" className="mt-3">{erreur}</Callout>}
        {resultat && (
          <div className="mt-3 space-y-2">
            {resultat.acceptes.length > 0 && (
              <Callout tone="ok" role="status">
                {resultat.acceptes.length} fichier{resultat.acceptes.length > 1 ? "s" : ""} accepté
                {resultat.acceptes.length > 1 ? "s" : ""}, analyse en cours.
              </Callout>
            )}
            {scannes.length > 0 && (
              <Callout tone="warn" title="Fichiers scannés">
                <ul>
                  {scannes.map((a) => (
                    <li key={a.candidat_id}>
                      <strong>{a.nom_fichier}</strong> : {MSG_SCANNE}
                    </li>
                  ))}
                </ul>
              </Callout>
            )}
            {resultat.rejetes.length > 0 && (
              <Callout
                tone="danger"
                title={`${resultat.rejetes.length} fichier${resultat.rejetes.length > 1 ? "s" : ""} rejeté${
                  resultat.rejetes.length > 1 ? "s" : ""
                }`}
              >
                <ul className="list-disc pl-5">
                  {resultat.rejetes.map((r, i) => (
                    <li key={`${r.nom_fichier}-${i}`}>
                      <strong>{r.nom_fichier}</strong> : {r.message}
                    </li>
                  ))}
                </ul>
              </Callout>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
