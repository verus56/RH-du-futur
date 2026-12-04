"use client";

import { useRouter } from "next/navigation";
import { useRef, useState, type ChangeEvent, type FormEvent } from "react";
import { ApiError, creerOffre, enregistrerCriteres, extraireTexteOffre, renommerOffre } from "@/lib/api";
import type { CritereBrouillon, NiveauCritere, OffreDetail } from "@/lib/types";
import { Badge, type Tone } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Callout } from "@/components/ui/Callout";
import { Label } from "@/components/ui/Card";
import { Field, Select, TextArea, TextInput, describedBy } from "@/components/ui/Field";
import Icon from "@/components/ui/Icon";

const NIVEAUX: { value: NiveauCritere; label: string; tone: Tone; aide: string }[] = [
  { value: "eliminatoire", label: "Éliminatoire", tone: "danger", aide: "Non rempli : le CV est écarté." },
  { value: "important", label: "Important", tone: "warn", aide: "Pèse fortement sur le verdict." },
  { value: "apprecie", label: "Apprécié", tone: "info", aide: "Un plus, jamais bloquant." },
];

const BARRE: Record<NiveauCritere, string> = {
  eliminatoire: "border-l-danger",
  important: "border-l-warn",
  apprecie: "border-l-info",
};

function messageErreur(e: unknown, contexte: "extraction" | "validation"): string {
  if (e instanceof ApiError) {
    if (e.status === 400 && contexte === "extraction") {
      return `Annonce inexploitable : ${e.message}`;
    }
    if (e.status === 503) {
      return "Service indisponible : la clé d'API du modèle de langage est absente ou invalide. Contactez l'administrateur.";
    }
    if (e.status === 502) {
      return "Le service d'analyse a renvoyé une réponse invalide. Réessayez dans un instant.";
    }
    if (e.status === 404) return "Offre introuvable.";
    return e.message;
  }
  return "Impossible de joindre le serveur. Vérifiez votre connexion et réessayez.";
}

function Etapes({ etape }: { etape: 1 | 2 }) {
  const items = ["Annonce", "Critères", "CV"];
  return (
    <ol aria-label="Étapes" className="mt-4 flex flex-wrap items-center gap-x-2 gap-y-1">
      {items.map((t, i) => {
        const n = i + 1;
        const etat = n < etape ? "fait" : n === etape ? "courant" : "avenir";
        return (
          <li key={t} className="flex items-center gap-2" aria-current={etat === "courant" ? "step" : undefined}>
            <span
              className={`grid h-7 w-7 place-items-center rounded-sm border font-mono text-small font-medium ${
                etat === "courant"
                  ? "border-ink bg-signal text-ink"
                  : etat === "fait"
                    ? "border-ink bg-ink text-ink-inverse"
                    : "border-line-strong text-ink-mute"
              }`}
            >
              {etat === "fait" ? <Icon name="check" size={14} /> : n}
            </span>
            <span className={`text-small ${etat === "avenir" ? "text-ink-mute" : "font-medium text-ink"}`}>{t}</span>
            {n < items.length && <span aria-hidden="true" className="mx-1 h-px w-6 bg-line-strong" />}
          </li>
        );
      })}
    </ol>
  );
}

export default function NouvelleOffrePage() {
  const router = useRouter();
  const [texte, setTexte] = useState("");
  const [chargement, setChargement] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  const [offre, setOffre] = useState<OffreDetail | null>(null);
  const [criteres, setCriteres] = useState<CritereBrouillon[]>([]);
  const [titre, setTitre] = useState("");
  const [reference, setReference] = useState("");
  const [enregistrement, setEnregistrement] = useState(false);
  const [erreurCriteres, setErreurCriteres] = useState<string | null>(null);
  const [importEnCours, setImportEnCours] = useState(false);
  const [importMessage, setImportMessage] = useState<string | null>(null);
  const fichierRef = useRef<HTMLInputElement>(null);

  async function importer(e: ChangeEvent<HTMLInputElement>) {
    const fichier = e.target.files?.[0];
    e.target.value = ""; // permet de réimporter le même fichier après une correction
    if (!fichier) return;
    setErreur(null);
    setImportMessage(null);
    setImportEnCours(true);
    try {
      const res = await extraireTexteOffre(fichier);
      setTexte(res.texte);
      setImportMessage(
        res.tronque
          ? `Texte importé depuis ${fichier.name}, mais tronqué : vérifiez la fin de l'annonce avant d'analyser.`
          : `Texte importé depuis ${fichier.name}. Relisez-le avant de lancer l'analyse.`,
      );
    } catch (err) {
      setErreur(
        err instanceof ApiError
          ? err.message
          : "Impossible de joindre le serveur. Vérifiez votre connexion et réessayez.",
      );
    } finally {
      setImportEnCours(false);
    }
  }

  async function analyser(e: FormEvent) {
    e.preventDefault();
    if (!texte.trim()) {
      setErreur("Collez le texte de l'annonce avant de lancer l'analyse.");
      return;
    }
    setErreur(null);
    setChargement(true);
    try {
      const res = await creerOffre(texte);
      setOffre(res);
      setTitre(res.titre ?? "");
      setReference(res.reference ?? "");
      setCriteres(
        res.criteres.map((c) => ({
          libelle: c.libelle,
          niveau: c.niveau,
          description: c.description,
          code: c.code,
        })),
      );
    } catch (err) {
      setErreur(messageErreur(err, "extraction"));
    } finally {
      setChargement(false);
    }
  }

  function modifier(i: number, patch: Partial<CritereBrouillon>) {
    setCriteres((cs) => cs.map((c, j) => (j === i ? { ...c, ...patch } : c)));
  }

  function supprimer(i: number) {
    setCriteres((cs) => cs.filter((_, j) => j !== i));
  }

  function ajouter() {
    setCriteres((cs) => [...cs, { libelle: "", niveau: "important", description: "", code: null }]);
  }

  async function valider(e: FormEvent) {
    e.preventDefault();
    if (!offre) return;
    if (!titre.trim()) {
      setErreurCriteres("Renseignez le titre du poste.");
      return;
    }
    if (criteres.length === 0) {
      setErreurCriteres("Conservez au moins un critère.");
      return;
    }
    if (criteres.some((c) => !c.libelle.trim())) {
      setErreurCriteres("Chaque critère doit avoir un libellé.");
      return;
    }
    setErreurCriteres(null);
    setEnregistrement(true);
    try {
      if (titre.trim() !== (offre.titre ?? "") || reference.trim() !== (offre.reference ?? "")) {
        await renommerOffre(offre.id, { titre: titre.trim(), reference: reference.trim() || null });
      }
      await enregistrerCriteres(
        offre.id,
        criteres.map((c) => ({ ...c, libelle: c.libelle.trim() })),
      );
      router.push(`/offres/${offre.id}`);
    } catch (err) {
      setErreurCriteres(messageErreur(err, "validation"));
      setEnregistrement(false);
    }
  }

  return (
    <section aria-labelledby="titre-nouvelle-offre" className="max-w-4xl">
      <div className="border-b-2 border-ink pb-4">
        <Label>Réception d&apos;une offre</Label>
        <h1 id="titre-nouvelle-offre" className="mt-1">
          Nouvelle offre
        </h1>
        <Etapes etape={offre ? 2 : 1} />
      </div>

      {!offre && (
        <form onSubmit={analyser} className="mt-6 space-y-4" noValidate>
          <div className="flex flex-wrap items-center gap-3">
            <Button
              variant="secondary"
              icon="upload"
              loading={importEnCours}
              disabled={chargement || importEnCours}
              onClick={() => fichierRef.current?.click()}
            >
              {importEnCours ? "Import en cours…" : "Importer un fichier (PDF ou DOCX)"}
            </Button>
            <input
              ref={fichierRef}
              type="file"
              accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
              className="hidden"
              onChange={importer}
              tabIndex={-1}
              aria-hidden="true"
            />
            {importMessage && (
              <p role="status" className="text-small text-ink-soft">
                {importMessage}
              </p>
            )}
          </div>
          <Field
            id="annonce"
            label="Texte de l'annonce"
            hint="Collez l'annonce complète ou importez-la depuis un fichier PDF ou DOCX. Les critères en sont extraits automatiquement."
            error={erreur}
          >
            <TextArea
              id="annonce"
              value={texte}
              onChange={(e) => setTexte(e.target.value)}
              rows={14}
              disabled={chargement || importEnCours}
              aria-invalid={erreur ? true : undefined}
              aria-describedby={describedBy("annonce", "x", erreur)}
              className="max-w-prose"
              placeholder="Collez ici le texte complet de l'annonce…"
            />
          </Field>
          <div className="flex flex-wrap items-center gap-3">
            <Button
              type="submit"
              variant="primary"
              loading={chargement}
              disabled={importEnCours}
              icon="list"
              className="w-full sm:w-auto"
            >
              {chargement ? "Analyse en cours…" : "Analyser l'annonce"}
            </Button>
            {chargement && (
              <p role="status" className="text-small text-ink-soft">
                Extraction des critères en cours, cela peut prendre quelques secondes.
              </p>
            )}
          </div>
        </form>
      )}

      {offre && (
        <form onSubmit={valider} className="mt-6 space-y-5" noValidate>
          <Callout tone="info" title="Relisez avant de valider">
            Ces critères servent de grille à la lecture de chaque CV. Modifiez, ajoutez ou supprimez :
            rien n&apos;est figé tant que vous n&apos;avez pas validé.
          </Callout>

          <div className="grid gap-4 rounded-lg border border-line bg-surface p-4 shadow-label sm:grid-cols-[1fr_14rem]">
            <Field
              id="titre-poste"
              label="Titre du poste"
              hint="Proposé d'après l'annonce ; il s'affiche dans la liste des offres et sur le tableau de bord."
            >
              <TextInput
                id="titre-poste"
                value={titre}
                maxLength={200}
                onChange={(e) => setTitre(e.target.value)}
                aria-describedby="titre-poste-hint"
              />
            </Field>
            <Field id="reference-offre" label="Référence" hint="Facultative (ex. ORV-LOG-2611).">
              <TextInput
                id="reference-offre"
                value={reference}
                maxLength={60}
                className="font-mono"
                onChange={(e) => setReference(e.target.value)}
                aria-describedby="reference-offre-hint"
              />
            </Field>
          </div>

          <ul className="space-y-4">
            {criteres.map((c, i) => {
              const niv = NIVEAUX.find((n) => n.value === c.niveau) ?? NIVEAUX[1];
              return (
                <li
                  key={i}
                  className={`rounded-lg border border-l-8 border-line bg-surface p-4 shadow-label ${BARRE[c.niveau]}`}
                >
                  <div className="mb-3 flex items-center justify-between gap-3">
                    <span className="font-mono text-micro tracking-wider text-ink-mute">
                      CRITÈRE {String(i + 1).padStart(2, "0")}
                    </span>
                    <Badge tone={niv.tone}>{niv.label}</Badge>
                  </div>
                  <div className="grid gap-4 md:grid-cols-[1fr_14rem]">
                    <div className="space-y-4">
                      <Field id={`libelle-${i}`} label={`Libellé du critère ${i + 1}`}>
                        <TextInput
                          id={`libelle-${i}`}
                          value={c.libelle}
                          onChange={(e) => modifier(i, { libelle: e.target.value })}
                        />
                      </Field>
                      <Field id={`desc-${i}`} label="Description">
                        <TextArea
                          id={`desc-${i}`}
                          value={c.description}
                          onChange={(e) => modifier(i, { description: e.target.value })}
                          rows={2}
                        />
                      </Field>
                    </div>
                    <div className="flex flex-col gap-3">
                      <Field id={`niveau-${i}`} label="Niveau" hint={niv.aide}>
                        <Select
                          id={`niveau-${i}`}
                          value={c.niveau}
                          aria-describedby={`niveau-${i}-hint`}
                          onChange={(e) => modifier(i, { niveau: e.target.value as NiveauCritere })}
                        >
                          {NIVEAUX.map((n) => (
                            <option key={n.value} value={n.value}>
                              {n.label}
                            </option>
                          ))}
                        </Select>
                      </Field>
                      <Button
                        variant="danger"
                        size="sm"
                        icon="trash"
                        onClick={() => supprimer(i)}
                        aria-label={`Supprimer le critère ${i + 1}`}
                        className="md:mt-auto"
                      >
                        Supprimer
                      </Button>
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>

          <Button icon="plus" onClick={ajouter} className="w-full sm:w-auto">
            Ajouter un critère
          </Button>

          {erreurCriteres && <Callout tone="danger">{erreurCriteres}</Callout>}

          <div className="sticky bottom-0 -mx-4 flex flex-col gap-2 border-t-2 border-ink bg-paper px-4 py-3 sm:flex-row sm:items-center sm:justify-between lg:-mx-8 lg:px-8">
            <p className="text-small text-ink-soft">
              {criteres.length} critère{criteres.length > 1 ? "s" : ""} à valider
            </p>
            <Button type="submit" variant="primary" loading={enregistrement} icon="check" className="w-full sm:w-auto">
              {enregistrement ? "Validation…" : "Valider les critères"}
            </Button>
          </div>
        </form>
      )}
    </section>
  );
}
