"use client";

import { useState } from "react";
import { Button } from "@/components/ui/Button";
import Icon from "@/components/ui/Icon";
import { t, type Lang } from "@/lib/i18n";
import ChoiceCard from "./ChoiceCard";
import MicPermissionTest from "./MicPermissionTest";
import VoiceConsent from "./VoiceConsent";
import VoiceStepTrail from "./VoiceStepTrail";
import { voiceSupported, type VoiceMode } from "./useVoiceMode";

interface Props {
  lang: Lang;
  voice: VoiceMode;
  backendAvailable: boolean;
  /** Appelé quand le candidat a terminé le test et veut commencer (11.2 y branchera la saisie vocale). */
  onReady: () => void;
}

/**
 * Parcours « voix » : choix (accueil), consentement, autorisation et test du micro, micro prêt.
 * Les étapes sont des écrans complets (le parcours reste court : 3 étapes).
 */
export default function VoiceEntry({ lang, voice, backendAvailable, onReady }: Props) {
  // Lu une seule fois : cette page n'est montée qu'après le chargement côté client.
  const [supported] = useState(voiceSupported);

  switch (voice.step) {
    case "consent":
      return (
        <VoiceConsent
          lang={lang}
          busy={voice.busy}
          error={voice.consentError}
          onAccept={() => void voice.accept()}
          onDecline={() => void voice.decline()}
        />
      );
    case "permission":
    case "test":
      return (
        <MicPermissionTest
          lang={lang}
          stream={voice.stream}
          onConfirm={voice.confirmTest}
          onFallbackText={voice.chooseText}
          onRetry={() => void voice.retryMic()}
        />
      );
    case "ready":
      return (
        <section aria-labelledby="mic-ready-title" className="flex flex-col gap-5">
          <VoiceStepTrail lang={lang} current={4} />
          <div className="flex flex-col items-start gap-3">
            <span className="flex h-14 w-14 items-center justify-center rounded-full border-2 border-ok bg-ok-bg text-ok">
              <Icon name="check" size={30} strokeWidth={2.25} />
            </span>
            <h1 id="mic-ready-title">{t(lang, "micReadyTitle")}</h1>
            <p role="status" aria-live="polite" className="text-lead text-ink-soft">
              {t(lang, "micReadyText")}
            </p>
          </div>
          <Button variant="primary" icon="chevron" full onClick={onReady} className="min-h-[3.25rem]">
            {t(lang, "micContinue")}
          </Button>
        </section>
      );
    default: {
      const reason = !backendAvailable
        ? t(lang, "voiceReason_backend_disabled")
        : !supported
          ? t(lang, "voiceReason_unsupported")
          : null;
      return (
        <ChoiceCard
          id="choix-voix"
          primary
          icon="mic"
          title={t(lang, "startVoice")}
          hint={t(lang, "startVoiceHint")}
          unavailableReason={reason}
          onClick={voice.start}
        />
      );
    }
  }
}
