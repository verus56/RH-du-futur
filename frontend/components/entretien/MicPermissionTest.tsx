"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Callout } from "@/components/ui/Callout";
import Icon, { Spinner } from "@/components/ui/Icon";
import { t, type Lang } from "@/lib/i18n";
import VoiceStepTrail from "./VoiceStepTrail";

interface Props {
  lang: Lang;
  /** Flux micro déjà autorisé ; null tant que la permission est en attente. */
  stream: MediaStream | null;
  onConfirm: () => void;
  onFallbackText: () => void;
  /** Relance la demande d'accès et le test. */
  onRetry?: () => void;
}

const SEGMENTS = 20;
const HEARD_THRESHOLD = 0.12;
const SILENT_AFTER_MS = 5000;

/** Jauge de niveau en direct (Web Audio AnalyserNode) ; renvoie un niveau 0..1 et « a-t-on entendu ? ». */
function useInputLevel(stream: MediaStream | null): { level: number; heard: boolean; waited: boolean } {
  const [level, setLevel] = useState(0);
  const [heard, setHeard] = useState(false);
  const [waited, setWaited] = useState(false);
  useEffect(() => {
    setHeard(false);
    setWaited(false);
    if (!stream) return;
    const timer = setTimeout(() => setWaited(true), SILENT_AFTER_MS);
    const Ctx =
      window.AudioContext ??
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Ctx) return () => clearTimeout(timer);
    const ctx = new Ctx();
    const source = ctx.createMediaStreamSource(stream);
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 512;
    source.connect(analyser);
    const data = new Uint8Array(analyser.fftSize);
    let raf = 0;
    const tick = () => {
      analyser.getByteTimeDomainData(data);
      let max = 0;
      for (const v of data) max = Math.max(max, Math.abs(v - 128));
      const lvl = Math.min(1, (max / 128) * 2);
      setLevel(lvl);
      if (lvl > HEARD_THRESHOLD) setHeard(true);
      raf = requestAnimationFrame(tick);
    };
    tick();
    return () => {
      clearTimeout(timer);
      cancelAnimationFrame(raf);
      source.disconnect();
      void ctx.close();
    };
  }, [stream]);
  return { level: stream ? level : 0, heard, waited };
}

export default function MicPermissionTest({ lang, stream, onConfirm, onFallbackText, onRetry }: Props) {
  const { level, heard, waited } = useInputLevel(stream);
  const pct = Math.round(level * 100);
  const lit = Math.round(level * SEGMENTS);

  if (!stream) {
    return (
      <section aria-labelledby="mic-test-title" className="flex flex-col gap-5">
        <VoiceStepTrail lang={lang} current={2} />
        <div>
          <h1 id="mic-test-title">{t(lang, "micRequestTitle")}</h1>
          <p role="status" aria-live="polite" className="mt-2 flex items-start gap-2 text-lead text-ink-soft">
            <span className="mt-1.5">
              <Spinner size={18} />
            </span>
            {t(lang, "micRequesting")}
          </p>
          <p className="mt-2 text-body text-ink-mute">{t(lang, "micRequestHint")}</p>
        </div>
        <Button full onClick={onFallbackText}>
          {t(lang, "micFallbackText")}
        </Button>
      </section>
    );
  }

  return (
    <section aria-labelledby="mic-test-title" className="flex flex-col gap-5">
      <VoiceStepTrail lang={lang} current={3} />
      <div>
        <h1 id="mic-test-title">{t(lang, "micTestTitle")}</h1>
        <p className="mt-2 text-lead text-ink-soft">{t(lang, "micTestHelp")}</p>
      </div>
      <div className="rounded-lg border border-line bg-surface p-4 shadow-label">
        <div className="flex items-center gap-3">
          <Icon name="mic" size={26} className={heard ? "text-ok" : "text-ink-mute"} />
          <div
            role="meter"
            aria-label={t(lang, "micLevel")}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={pct}
            className="flex h-8 flex-1 items-stretch gap-[3px]"
          >
            {Array.from({ length: SEGMENTS }, (_, i) => (
              <span
                key={i}
                className={`flex-1 rounded-[2px] border ${
                  i < lit ? "border-ok bg-ok" : "border-line bg-sunken"
                }`}
              />
            ))}
          </div>
        </div>
        <div role="status" aria-live="polite" className="mt-3 min-h-[2.5rem]">
          {heard ? (
            <p className="flex items-center gap-2 text-small font-semibold text-ok">
              <Icon name="check" size={18} />
              {t(lang, "micHearing")}
            </p>
          ) : waited ? (
            <Callout tone="warn">{t(lang, "micSilent")}</Callout>
          ) : null}
        </div>
      </div>
      <div className="flex flex-col gap-2">
        <Button variant="primary" icon="check" full onClick={onConfirm} className="min-h-[3.25rem]">
          {t(lang, "micHeard")}
        </Button>
        <div className="grid grid-cols-2 gap-2">
          {onRetry ? (
            <Button size="sm" icon="refresh" onClick={onRetry}>
              {t(lang, "micRetry")}
            </Button>
          ) : null}
          <Button size="sm" icon="edit" onClick={onFallbackText}>
            {t(lang, "micFallbackText")}
          </Button>
        </div>
      </div>
    </section>
  );
}
