"use client";

// Dialogue de décision finale (exigences 25.1-25.3, 25.5-25.7, 25.10-25.12, 22.5, 22.6).
// Brouillon généré par le Backend, modifiable ; la décision n'est enregistrée qu'à la
// confirmation explicite. Fermer le dialogue (Échap, Annuler) ne produit aucun effet.
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { ApiError, creerDecisionFinale, envoyerMessage, modifierMessage } from "@/lib/api";
import { ERREURS, messageErreurKanban } from "@/lib/kanbanTexts";
import type { MessageSortie, StatutEvaluation, TypeDecisionFinale } from "@/lib/types";
import { Button } from "@/components/ui/Button";
import { Callout, InlineFeedback } from "@/components/ui/Callout";
import { Field, TextArea } from "@/components/ui/Field";
import { Skeleton } from "@/components/ui/Skeleton";

export interface CandidatDecision {
  id: string;
  /** Nom affiché (nom du fichier à défaut). */
  nom: string;
  /** Statut de l'évaluation finale ; null/absent si aucune évaluation. */
  statut_evaluation?: StatutEvaluation | null;
  /** Langue du message affichée à titre indicatif. */
  langue?: "fr" | "en" | null;
}

export const TEXTES_DECISION = {
  titre: (type: TypeDecisionFinale, nom: string) =>
    type === "accepter" ? `Accepter la candidature de ${nom}` : `Refuser la candidature de ${nom}`,
  rappel: "La décision appartient au recruteur. Relisez et modifiez le message avant de confirmer.",
  avertissementTitre: "Décision prise sans évaluation terminée",
  avertissement:
    "L'évaluation de ce candidat n'est pas terminée. Vous pouvez tout de même décider.",
  champ: "Message au candidat",
  langue: (l: string) => `Langue du message : ${l === "en" ? "anglais" : "français"}`,
  brouillonNonEnvoye: "Brouillon non envoyé : aucune décision n'est enregistrée tant que vous n'avez pas confirmé.",
  chargement: "Génération du brouillon en cours",
  confirmer: "Confirmer l'envoi (simulé)",
  envoi: "Envoi en cours",
  fermer: "Fermer sans envoyer",
  fermerApres: "Fermer",
  enregistree: (date: string) => `Décision enregistrée : message envoyé (simulé) le ${date}`,
  reessayer: "Réessayer",
} as const;

function formaterDate(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? iso
    : d.toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
}

/** Vrai si la décision se prend sans évaluation terminée (null, en_cours ou échec). */
export function evaluationIncomplete(statut: StatutEvaluation | null | undefined): boolean {
  return statut == null || statut === "en_cours" || statut === "echec";
}

function messageErreur(err: unknown): string {
  return err instanceof ApiError ? messageErreurKanban(err.code, err.message) : ERREURS.action;
}

interface DialogProps {
  candidat: CandidatDecision;
  type: TypeDecisionFinale;
  onClose: () => void;
  onDone?: () => void;
}

export default function FinalDecisionDialog({ candidat, type, onClose, onDone }: DialogProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const titreId = useId();
  const champId = useId();
  const [message, setMessage] = useState<MessageSortie | null>(null);
  const [texte, setTexte] = useState("");
  const [chargement, setChargement] = useState(true);
  const [erreur, setErreur] = useState<string | null>(null);
  const [envoiEnCours, setEnvoiEnCours] = useState(false);
  const [envoye, setEnvoye] = useState<MessageSortie | null>(null);
  const verrou = useRef(false);
  const [essai, setEssai] = useState(0);

  // Ouverture modale native : piège de focus, Échap et retour du focus au déclencheur.
  useEffect(() => {
    const d = ref.current;
    if (d && !d.open) d.showModal();
    return () => {
      if (d?.open) d.close();
    };
  }, []);

  // Brouillon : le Backend crée ou réutilise le brouillon existant.
  useEffect(() => {
    let annule = false;
    setChargement(true);
    setErreur(null);
    creerDecisionFinale(candidat.id, type)
      .then((t) => {
        if (annule) return;
        if (!t.message) {
          setErreur(ERREURS.action);
          return;
        }
        setMessage(t.message);
        setTexte(t.message.contenu);
        if (t.message.statut === "envoyé (simulé)") setEnvoye(t.message);
      })
      .catch((e) => !annule && setErreur(messageErreur(e)))
      .finally(() => !annule && setChargement(false));
    return () => {
      annule = true;
    };
  }, [candidat.id, type, essai]);

  const confirmer = useCallback(async () => {
    if (verrou.current || !message || envoye) return; // double confirmation sans effet
    verrou.current = true;
    setEnvoiEnCours(true);
    setErreur(null);
    try {
      if (texte !== message.contenu) await modifierMessage(candidat.id, message.id, texte);
      const m = await envoyerMessage(candidat.id, message.id);
      setEnvoye(m);
      onDone?.();
    } catch (e) {
      setErreur(messageErreur(e));
    } finally {
      verrou.current = false;
      setEnvoiEnCours(false);
    }
  }, [candidat.id, message, texte, envoye, onDone]);

  const titre = TEXTES_DECISION.titre(type, candidat.nom);
  const avertir = !envoye && evaluationIncomplete(candidat.statut_evaluation);
  const langue = candidat.langue ?? null;

  return (
    <dialog
      ref={ref}
      aria-labelledby={titreId}
      onClose={onClose}
      className="w-[min(40rem,calc(100vw-2rem))] rounded-lg border border-line-strong bg-surface p-0 text-ink shadow-label backdrop:bg-black/40"
      data-testid="final-decision-dialog"
    >
      <div className="space-y-4 p-5">
        <h2 id={titreId} className="text-h3 font-semibold">
          {titre}
        </h2>
        <p className="text-small text-ink-mute">{TEXTES_DECISION.rappel}</p>

        {avertir && (
          <Callout tone="warn" title={TEXTES_DECISION.avertissementTitre} role="status">
            {TEXTES_DECISION.avertissement}
          </Callout>
        )}

        {chargement ? (
          <div role="status" aria-live="polite">
            <span className="sr-only">{TEXTES_DECISION.chargement}</span>
            <Skeleton className="h-32 w-full" />
          </div>
        ) : message ? (
          <Field
            id={champId}
            label={TEXTES_DECISION.champ}
            hint={langue ? TEXTES_DECISION.langue(langue) : undefined}
          >
            <TextArea
              id={champId}
              rows={9}
              value={texte}
              onChange={(e) => setTexte(e.target.value)}
              disabled={envoiEnCours || !!envoye}
            />
          </Field>
        ) : null}

        {!envoye && message && (
          <p className="text-small text-ink-mute" data-testid="brouillon-non-envoye">
            {TEXTES_DECISION.brouillonNonEnvoye}
          </p>
        )}

        <InlineFeedback
          error={erreur}
          info={envoye ? TEXTES_DECISION.enregistree(formaterDate(envoye.date_envoi)) : null}
        />

        <div className="flex flex-wrap justify-end gap-2">
          {envoye ? (
            <Button variant="primary" onClick={() => ref.current?.close()}>
              {TEXTES_DECISION.fermerApres}
            </Button>
          ) : (
            <>
              <Button variant="secondary" onClick={() => ref.current?.close()}>
                {TEXTES_DECISION.fermer}
              </Button>
              {!message && !chargement && (
                <Button variant="secondary" onClick={() => setEssai((n) => n + 1)}>
                  {TEXTES_DECISION.reessayer}
                </Button>
              )}
              <Button
                variant="primary"
                loading={envoiEnCours}
                disabled={!message || chargement || texte.trim() === ""}
                onClick={confirmer}
              >
                {envoiEnCours ? TEXTES_DECISION.envoi : TEXTES_DECISION.confirmer}
              </Button>
            </>
          )}
        </div>
      </div>
    </dialog>
  );
}

// --- Contexte : openDecision(candidat, type) pour le tableau, les cartes et la fiche ---

interface Ouverture {
  candidat: CandidatDecision;
  type: TypeDecisionFinale;
}

interface FinalDecisionContextValue {
  openDecision: (candidat: CandidatDecision, type: TypeDecisionFinale) => void;
}

const FinalDecisionContext = createContext<FinalDecisionContextValue | null>(null);

export function FinalDecisionProvider({
  children,
  onDone,
}: {
  children: ReactNode;
  /** Appelé après un envoi confirmé (rechargement du tableau, de la fiche). */
  onDone?: () => void;
}) {
  const [ouvert, setOuvert] = useState<Ouverture | null>(null);
  const declencheur = useRef<HTMLElement | null>(null);

  const openDecision = useCallback((candidat: CandidatDecision, type: TypeDecisionFinale) => {
    declencheur.current = document.activeElement as HTMLElement | null;
    setOuvert({ candidat, type });
  }, []);

  const fermer = useCallback(() => {
    setOuvert(null);
    const el = declencheur.current;
    // Le dialogue natif restitue déjà le focus ; ceci couvre un déclencheur remonté entre-temps.
    if (el && el.isConnected) requestAnimationFrame(() => el.focus());
  }, []);

  const valeur = useMemo(() => ({ openDecision }), [openDecision]);

  return (
    <FinalDecisionContext.Provider value={valeur}>
      {children}
      {ouvert && (
        <FinalDecisionDialog
          key={`${ouvert.candidat.id}-${ouvert.type}`}
          candidat={ouvert.candidat}
          type={ouvert.type}
          onClose={fermer}
          onDone={onDone}
        />
      )}
    </FinalDecisionContext.Provider>
  );
}

/** Expose openDecision ; sans fournisseur, l'appel est sans effet. */
export function useFinalDecision(): FinalDecisionContextValue {
  return useContext(FinalDecisionContext) ?? { openDecision: () => {} };
}
