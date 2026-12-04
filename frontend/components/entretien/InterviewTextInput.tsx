"use client";

import { useState, type FormEvent, type KeyboardEvent } from "react";
import { t, type Lang } from "@/lib/i18n";
import { Button } from "@/components/ui/Button";
import { TextArea } from "@/components/ui/Field";

interface Props {
  lang: Lang;
  /** Entretien clos : la saisie est bloquée. */
  closed: boolean;
  sending: boolean;
  /** Texte initial (ex. transcription reprise depuis le mode vocal). */
  initialText?: string;
  /** Point d'envoi unique ; renvoie true si la réponse a été acceptée par le Backend. */
  onSubmit: (texte: string) => Promise<boolean>;
}

/** Saisie en Mode_Texte. Le texte est conservé en cas d'échec réseau pour pouvoir réessayer. */
export default function InterviewTextInput({ lang, closed, sending, initialText = "", onSubmit }: Props) {
  const [texte, setTexte] = useState(initialText);
  const desactive = closed || sending;

  async function envoyer(e?: FormEvent) {
    e?.preventDefault();
    if (desactive || !texte.trim()) return;
    if (await onSubmit(texte)) setTexte("");
  }

  function surTouche(e: KeyboardEvent<HTMLTextAreaElement>) {
    // Entrée envoie, Maj+Entrée insère un retour à la ligne.
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void envoyer();
    }
  }

  if (closed) {
    return (
      <p className="min-h-touch rounded bg-sunken px-4 py-3 text-center text-body text-ink-soft">
        {t(lang, "closedInput")}
      </p>
    );
  }

  return (
    <form onSubmit={envoyer} className="flex items-end gap-2">
      <label htmlFor="reponse-candidat" className="sr-only">
        {t(lang, "inputLabel")}
      </label>
      <TextArea
        id="reponse-candidat"
        rows={2}
        value={texte}
        onChange={(e) => setTexte(e.target.value)}
        onKeyDown={surTouche}
        disabled={desactive}
        placeholder={t(lang, "inputPlaceholder")}
        maxLength={2000}
        enterKeyHint="send"
        className="min-w-0 flex-1 resize-none"
      />
      <Button
        type="submit"
        variant="primary"
        icon="send"
        loading={sending}
        disabled={desactive || !texte.trim()}
        className="min-h-[3.25rem]"
      >
        {sending ? t(lang, "sending") : t(lang, "send")}
      </Button>
    </form>
  );
}
