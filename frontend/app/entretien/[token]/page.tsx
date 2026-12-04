"use client";

// Page candidat du Pré-entretien (tâche 9.5 ; exigences 10.2-10.6, 12.1, 12.2, 12.8, 15.2).
// Composition : accueil -> (consentement, micro, test) -> écran d'entretien -> clôture.
// Mobile d'abord : colonne centrée, question en « carte de sous-titre », zone du pouce en bas.

import { useParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Callout } from "@/components/ui/Callout";
import Icon from "@/components/ui/Icon";
import { Skeleton, SkeletonCard, LoadingAnnouncer } from "@/components/ui/Skeleton";
import CandidateShell from "@/components/entretien/CandidateShell";
import ModeSwitch from "@/components/entretien/ModeSwitch";
import TranscriptEditor from "@/components/entretien/TranscriptEditor";
import { useQuestionAudio } from "@/components/entretien/useQuestionAudio";
import VoiceInput from "@/components/entretien/VoiceInput";
import InterviewChat from "@/components/entretien/InterviewChat";
import InterviewClosing from "@/components/entretien/InterviewClosing";
import InterviewTextInput from "@/components/entretien/InterviewTextInput";
import InterviewWelcome from "@/components/entretien/InterviewWelcome";
import VoiceEntry from "@/components/entretien/VoiceEntry";
import { useInterview } from "@/components/entretien/useInterview";
import { useVoiceMode, voiceSupported } from "@/components/entretien/useVoiceMode";
import { LIEN_INVALIDE, LIEN_INVALIDE_AIDE, t, type DictKey } from "@/lib/i18n";

export default function EntretienPage() {
  const params = useParams<{ token: string }>();
  const token = params.token;
  const iv = useInterview(token);
  const { lang, phase, etat } = iv;
  const voice = useVoiceMode({
    token,
    backendAvailable: etat?.mode_vocal_disponible ?? false,
    alreadyConsented: etat?.voice_consent === true,
  });
  const { step: voiceStep, reason: voiceReason } = voice;
  const { demarrer } = iv;
  const [transcript, setTranscript] = useState<string | null>(null);
  const [draft, setDraft] = useState<{ key: number; text: string }>({ key: 0, text: "" });
  const audio = useQuestionAudio(token);
  const { play: playAudio, stop: stopAudio, unlock: unlockAudio } = audio;
  const voiceActive = voiceStep === "ready";
  const questionIndex = etat?.question?.index ?? null;
  const playedRef = useRef<string | null>(null);

  // Lecture automatique (mode vocal uniquement) : nouvelle question, puis message de clôture.
  // Le mode texte n'appelle jamais les endpoints audio.
  useEffect(() => {
    if (!voiceActive) {
      playedRef.current = null;
      stopAudio();
      return;
    }
    if (iv.sending) return;
    let cle: string | null = null;
    let cible: number | "closing" | null = null;
    if (phase === "chat" && questionIndex) {
      cle = `q${questionIndex}`;
      cible = questionIndex;
    } else if (phase === "closed") {
      cle = "closing";
      cible = "closing";
    }
    if (cle && cible !== null && playedRef.current !== cle) {
      playedRef.current = cle;
      void playAudio(cible);
    }
  }, [voiceActive, phase, questionIndex, iv.sending, playAudio, stopAudio]);

  const basculerTexte = (texte?: string) => {
    stopAudio();
    setDraft((d) => ({ key: d.key + 1, text: texte ?? transcript ?? "" }));
    setTranscript(null);
    voice.switchToText();
  };

  const basculerVoix = () => {
    unlockAudio(); // geste utilisateur : autorise la lecture automatique des questions
    voice.switchToVoice();
  };

  const voiceOnBackend = etat?.mode_vocal_disponible ?? false;
  const peutBasculer = voiceOnBackend && voiceSupported();

  // Repli en mode texte : on passe directement au chat (10.10, 10.11, 16.10).
  useEffect(() => {
    if (phase === "welcome" && voiceStep === "fallback_text") demarrer();
  }, [phase, voiceStep, demarrer]);

  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  if (phase === "loading") {
    return (
      <CandidateShell lang={lang}>
        <LoadingAnnouncer>{t(lang, "loading")}</LoadingAnnouncer>
        <div className="flex flex-col gap-4" aria-hidden="true">
          <Skeleton className="h-4 w-40" />
          <Skeleton className="h-10 w-4/5" />
          <Skeleton className="h-16 w-full" />
          <SkeletonCard />
          <Skeleton className="h-20 w-full" />
        </div>
      </CandidateShell>
    );
  }

  if (phase === "invalid") {
    // Page neutre : aucune information sur le Candidat ni sur l'Offre (10.4).
    return (
      <CandidateShell lang="fr" stamp="Pré-entretien · Pre-interview">
        <div className="my-auto flex flex-col items-start gap-4 py-8">
          <span className="flex h-14 w-14 items-center justify-center rounded-full border-2 border-ink bg-sunken text-ink">
            <Icon name="link" size={28} />
          </span>
          <div>
            <h1 lang="fr">{LIEN_INVALIDE.fr}</h1>
            <p lang="fr" className="mt-2 max-w-prose text-body text-ink-soft">
              {LIEN_INVALIDE_AIDE.fr}
            </p>
          </div>
          <div className="w-full border-t-2 border-dashed border-line-strong pt-4">
            <p lang="en" className="text-lead font-medium text-ink">
              {LIEN_INVALIDE.en}
            </p>
            <p lang="en" className="mt-1 max-w-prose text-body text-ink-soft">
              {LIEN_INVALIDE_AIDE.en}
            </p>
          </div>
        </div>
      </CandidateShell>
    );
  }

  if (phase === "load_error" || !etat) {
    return (
      <CandidateShell lang={lang}>
        <div className="my-auto flex flex-col items-start gap-4 py-8">
          <Callout tone="danger" className="w-full">
            {t(lang, "loadError")}
          </Callout>
          <Button variant="primary" icon="refresh" onClick={() => void iv.recharger()}>
            {t(lang, "retry")}
          </Button>
        </div>
      </CandidateShell>
    );
  }

  // Étapes vocales (consentement, autorisation du micro, test) : écrans complets, à tout moment
  // de l'entretien. La question en cours et le fil sont conservés dans l'état et reviennent à la sortie.
  const enEtape = voiceStep === "consent" || voiceStep === "permission" || voiceStep === "test";

  if (phase === "welcome" && (enEtape || voiceStep === "ready")) {
    return (
      <CandidateShell lang={lang}>
        <VoiceEntry
          lang={lang}
          voice={voice}
          backendAvailable={etat.mode_vocal_disponible}
          onReady={() => {
            unlockAudio(); // geste utilisateur : la première question pourra être lue
            iv.demarrer();
          }}
        />
      </CandidateShell>
    );
  }

  if (phase === "welcome") {
    return (
      <CandidateShell lang={lang}>
        <InterviewWelcome
          lang={lang}
          resuming={etat.nb_echanges > 0}
          jobTitle={etat.titre_poste}
          busyLangue={iv.busyLangue}
          voiceAvailable={peutBasculer}
          onLanguage={(l) => void iv.choisirLangue(l)}
          onStartText={iv.demarrer}
        >
          <VoiceEntry
            lang={lang}
            voice={voice}
            backendAvailable={etat.mode_vocal_disponible}
            onReady={() => undefined}
          />
        </InterviewWelcome>
        <div role="alert" className="empty:hidden">
          {iv.networkError ? (
            <Callout tone="danger" className="mt-4">
              {t(lang, "networkError")}
            </Callout>
          ) : null}
        </div>
      </CandidateShell>
    );
  }

  if (enEtape) {
    return (
      <CandidateShell lang={lang}>
        <VoiceEntry lang={lang} voice={voice} backendAvailable={etat.mode_vocal_disponible} onReady={() => undefined} />
      </CandidateShell>
    );
  }

  const clos = phase === "closed";

  const notices = (
    <div role="status" aria-live="polite" className="flex flex-col gap-2 empty:hidden">
      {voiceStep === "fallback_text" && voiceReason && !clos ? (
        <Callout tone="info">
          {t(lang, `voiceReason_${voiceReason}` as DictKey)} {t(lang, "voiceFallbackNotice")}
        </Callout>
      ) : null}
      {voiceStep === "ready" && audio.failed && !clos ? (
        <Callout tone="warn">{t(lang, "ttsFailedNotice")}</Callout>
      ) : null}
    </div>
  );

  const dock = clos ? null : (
    <div className="flex flex-col gap-3">
      <div role="alert" className="empty:hidden">
        {iv.networkError ? <Callout tone="danger">{t(lang, "sendError")}</Callout> : null}
      </div>
      <ModeSwitch
        lang={lang}
        mode={voiceStep === "ready" ? "voice" : "text"}
        voiceUnavailableReason={
          peutBasculer
            ? null
            : t(lang, voiceOnBackend ? "voiceReason_unsupported" : "voiceReason_backend_disabled")
        }
        onVoice={basculerVoix}
        onText={() => basculerTexte()}
      />
      {voiceStep === "ready" ? (
        transcript ? (
          // Envoi uniquement après confirmation du candidat (11.12) ; input_mode "voice".
          <TranscriptEditor
            key={transcript}
            lang={lang}
            initialText={transcript}
            sending={iv.sending}
            onSend={async (texte) => {
              const ok = await iv.submitAnswer(texte, "voice");
              if (ok) setTranscript(null);
              return ok;
            }}
            onRerecord={() => setTranscript(null)}
            onWriteInstead={(texte) => basculerTexte(texte)}
          />
        ) : (
          <VoiceInput
            token={token}
            lang={lang}
            playing={audio.playing || audio.loading}
            stopPlayback={stopAudio}
            disabled={iv.sending}
            onTranscript={(text) => setTranscript(text)}
            onFallbackToText={() => {
              stopAudio();
              voice.chooseText();
            }}
          />
        )
      ) : (
        <InterviewTextInput
          key={draft.key}
          lang={lang}
          closed={clos}
          sending={iv.sending}
          initialText={draft.text}
          onSubmit={(texte) => iv.submitAnswer(texte, "text")}
        />
      )}
    </div>
  );

  return (
    <CandidateShell lang={lang} dock={dock}>
      {!clos ? <h1 className="sr-only">{t(lang, "stampLabel")}</h1> : null}
      <InterviewChat
        lang={lang}
        messages={iv.messages}
        questionIndex={questionIndex}
        totalQuestions={etat?.nb_questions_total ?? null}
        closed={clos}
        voice={{
          active: voiceActive && !clos,
          loading: audio.loading,
          playing: audio.playing,
          onReplay: () => {
            if (questionIndex) void playAudio(questionIndex);
          },
        }}
        footer={
          clos ? (
            <InterviewClosing
              lang={lang}
              messageFinal={etat.message_final}
              messageCloture={etat.message_cloture}
              speaking={voiceActive && (audio.loading || audio.playing)}
            />
          ) : (
            notices
          )
        }
      />
    </CandidateShell>
  );
}
