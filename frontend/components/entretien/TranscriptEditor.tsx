"use client";

import { useState } from "react";
import { t, type Lang } from "@/lib/i18n";
import { Button } from "@/components/ui/Button";
import { TextArea } from "@/components/ui/Field";

export const MAX_REPONSE_CHARS = 2000;

interface Props {
  lang: Lang;
  /** Transcription proposée ; le candidat peut la modifier avant de confirmer (11.12). */
  initialText: string;
  sending: boolean;
  /** Envoi après confirmation ; renvoie true si accepté par le Backend. */
  onSend: (texte: string) => Promise<boolean>;
  onRerecord: () => void;
  onWriteInstead: (texte: string) => void;
}

/** Zone modifiable : rien n'est envoyé tant que le candidat n'a pas appuyé sur « Envoyer ». */
export default function TranscriptEditor({
  lang,
  initialText,
  sending,
  onSend,
  onRerecord,
  onWriteInstead,
}: Props) {
  const [texte, setTexte] = useState(initialText.slice(0, MAX_REPONSE_CHARS));
  return (
    <section className="flex flex-col gap-2">
      <label htmlFor="transcription" className="text-small font-medium text-ink">
        {t(lang, "trTitle")}
      </label>
      <TextArea
        id="transcription"
        rows={3}
        value={texte}
        maxLength={MAX_REPONSE_CHARS}
        disabled={sending}
        onChange={(e) => setTexte(e.target.value)}
        className="resize-none"
      />
      <p className="text-right font-mono text-micro text-ink-mute" aria-hidden="true">
        {texte.length}/{MAX_REPONSE_CHARS} {t(lang, "trCount")}
      </p>
      <Button
        variant="primary"
        icon="send"
        full
        loading={sending}
        disabled={sending || !texte.trim()}
        onClick={() => void onSend(texte)}
        className="min-h-[3.25rem]"
      >
        {sending ? t(lang, "sending") : t(lang, "send")}
      </Button>
      <div className="grid grid-cols-2 gap-2">
        <Button size="sm" icon="mic" disabled={sending} onClick={onRerecord}>
          {t(lang, "trRerecord")}
        </Button>
        <Button size="sm" icon="edit" disabled={sending} onClick={() => onWriteInstead(texte)}>
          {t(lang, "trWriteInstead")}
        </Button>
      </div>
    </section>
  );
}
