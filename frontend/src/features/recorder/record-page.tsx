import { CircleCheck, Pause, Play, Smartphone } from "lucide-react";
import { useCallback, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";
import { Button } from "../../components/ui/button";
import { Input } from "../../components/ui/input";
import { Dialog } from "../../components/ui/modal";
import { RecordButton } from "../../components/ui/record-button";
import { Badge } from "../../components/ui/status-chip";
import { formatDuration } from "../../lib/format";
import { LiveTranscript } from "./live-transcript";
import { isIos } from "./media";
import { isLocalId } from "./recorder-controller";
import { useElapsedMs, useRecorder } from "./use-recorder";
import { Waveform } from "./waveform";

const GLOW_BASE_OPACITY = 0.3;

export function RecordPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { state, controller } = useRecorder();
  const glowRef = useRef<HTMLDivElement>(null);
  const [confirmStop, setConfirmStop] = useState(false);

  const { phase, meetingId } = state;
  const live = phase === "recording" || phase === "paused";
  const busy = phase === "starting" || phase === "finishing";
  const upload = meetingId ? state.uploads[meetingId] : undefined;

  // Loudness drives the glow behind the button; written straight to the DOM, no re-render per frame.
  const onLevel = useCallback((level: number) => {
    const el = glowRef.current;
    if (!el) return;
    el.style.transform = `scale(${1 + level * 0.5})`;
    el.style.opacity = String(GLOW_BASE_OPACITY + level * 0.7);
  }, []);

  const stop = async () => {
    setConfirmStop(false);
    const id = await controller.stop();
    if (id) navigate(`/m/${id}`);
  };
  const retryFinish = async () => {
    if (!meetingId) return;
    const id = await controller.finalize(meetingId);
    if (id) navigate(`/m/${id}`);
  };
  const onMainButton = () => {
    if (phase === "idle") void controller.start(state.title);
    else if (live) setConfirmStop(true);
  };

  const mainLabel = live ? t("recorder.stop") : t("recorder.start");
  const phaseText = {
    idle: t("recorder.tapToStart"),
    starting: t("recorder.starting"),
    recording: t("recorder.recording"),
    paused: t("recorder.paused"),
    interrupted: t("recorder.interrupted.title"),
    finishing: t("recorder.finishing"),
  }[phase];

  return (
    <section className="flex flex-col gap-5">
      <h1 className="font-display text-title font-semibold">{t("pages.record")}</h1>

      <Input
        label={t("recorder.titleLabel")}
        hint={phase === "idle" ? t("recorder.titleHint") : undefined}
        placeholder={t("recorder.titlePlaceholder")}
        value={state.title}
        maxLength={200}
        disabled={phase === "starting" || phase === "finishing"}
        onChange={(e) => controller.setTitle(e.target.value)}
        onBlur={() => void controller.commitTitle()}
      />

      <div className="flex flex-col items-center gap-3 py-2">
        <div className="relative grid size-60 place-items-center">
          <div
            ref={glowRef}
            aria-hidden
            style={{ opacity: GLOW_BASE_OPACITY }}
            className="absolute inset-8 rounded-full bg-aurora blur-3xl will-change-transform motion-reduce:hidden"
          />
          <RecordButton
            size="xl"
            recording={live}
            label={mainLabel}
            onClick={onMainButton}
            disabled={busy || phase === "interrupted"}
          />
        </div>

        <ElapsedTimer baseMs={state.baseMs} runningSince={state.runningSince} />
        <p className="text-sm text-muted" role="status">
          {phaseText}
        </p>

        <Waveform
          analyser={state.analyser}
          active={phase === "recording"}
          onLevel={onLevel}
          className="h-20 w-full max-w-md"
        />

        {live && (
          <Button
            variant="ghost"
            size="lg"
            onClick={() => (phase === "paused" ? controller.resume() : controller.pause())}
          >
            {phase === "paused" ? (
              <>
                <Play className="size-5" aria-hidden /> {t("recorder.resume")}
              </>
            ) : (
              <>
                <Pause className="size-5" aria-hidden /> {t("recorder.pause")}
              </>
            )}
          </Button>
        )}
      </div>

      {state.micMuted && live && (
        <p role="alert" className="rounded-control bg-warning/15 px-4 py-3 text-warning">
          {t("recorder.micMuted")}
        </p>
      )}

      {phase === "interrupted" && meetingId && (
        <div
          role="alert"
          className="space-y-3 rounded-card border border-warning/40 bg-warning/10 p-4"
        >
          <p className="font-semibold">{t("recorder.interrupted.title")}</p>
          <p className="text-sm">{t("recorder.interrupted.body")}</p>
          <div className="flex flex-col gap-2 sm:flex-row">
            <Button onClick={() => void controller.continueRecording(meetingId)}>
              {t("recorder.interrupted.continue")}
            </Button>
            <Button variant="ghost" onClick={() => void stop()}>
              {t("recorder.interrupted.finish")}
            </Button>
          </div>
        </div>
      )}

      {meetingId && (
        <div role="status" className="flex justify-center">
          <UploadStatus status={upload} local={isLocalId(meetingId)} />
        </div>
      )}

      {upload?.stall === "auth" && phase === "finishing" && (
        <Button variant="ghost" onClick={() => void retryFinish()}>
          {t("recorder.retry")}
        </Button>
      )}

      {state.error && (
        <div
          role="alert"
          className="space-y-3 rounded-card border border-danger/40 bg-danger/10 p-4"
        >
          <p>{t(`recorder.errors.${state.error}`)}</p>
          <div className="flex gap-2">
            {state.error === "finish" && (
              <Button variant="ghost" onClick={() => void retryFinish()}>
                {t("recorder.retry")}
              </Button>
            )}
            <Button variant="ghost" onClick={() => controller.dismissError()}>
              {t("ui.dismiss")}
            </Button>
          </div>
        </div>
      )}

      {meetingId && !isLocalId(meetingId) && phase !== "idle" && phase !== "starting" && (
        <LiveTranscript key={meetingId} meetingId={meetingId} />
      )}

      {isIos() && (
        <p className="flex items-start gap-2 text-sm text-muted">
          <Smartphone className="mt-0.5 size-4 shrink-0" aria-hidden />
          {t("recorder.iosHint")}
        </p>
      )}

      <Dialog
        open={confirmStop && live}
        onClose={() => setConfirmStop(false)}
        title={t("recorder.stopConfirm.title")}
        description={t("recorder.stopConfirm.body")}
      >
        <div className="flex flex-col gap-2 pb-4">
          <Button onClick={() => void stop()} data-autofocus>
            {t("recorder.stopConfirm.confirm")}
          </Button>
          <Button variant="ghost" onClick={() => setConfirmStop(false)}>
            {t("recorder.stopConfirm.cancel")}
          </Button>
        </div>
      </Dialog>
    </section>
  );
}

/** "Everything saved" vs. what is still waiting: the reassurance that makes long recordings bearable. */
function UploadStatus({
  status,
  local,
}: {
  status: { pending: number; state: string; stall?: string } | undefined;
  /** Started without a connection: nothing can be uploaded before the meeting exists. */
  local: boolean;
}) {
  const { t } = useTranslation();
  if (local) {
    return (
      <Badge tone="warning" className="self-center">
        {t("recorder.upload.offline")}
      </Badge>
    );
  }
  const pending = status?.pending ?? 0;
  if (status?.stall) {
    return (
      <Badge tone="danger" className="self-center">
        {t(`recorder.stalled.${status.stall as "auth" | "rejected" | "gap"}`)}
      </Badge>
    );
  }
  if (status?.state === "offline" || status?.state === "retrying") {
    return (
      <Badge tone="warning" className="self-center">
        {t(status.state === "offline" ? "recorder.upload.offline" : "recorder.upload.retrying")}
      </Badge>
    );
  }
  if (pending > 1) {
    return (
      <Badge tone="primary" running className="self-center">
        {t("recorder.upload.pending", { count: pending })}
      </Badge>
    );
  }
  // At most the chunk that is being written right now.
  return (
    <Badge tone="success" className="self-center">
      <CircleCheck className="size-3.5" aria-hidden /> {t("recorder.upload.saved")}
    </Badge>
  );
}

/** Own component: only this re-renders while the clock runs, not the whole page. */
function ElapsedTimer(props: { baseMs: number; runningSince: number | null }) {
  const { t } = useTranslation();
  const elapsed = useElapsedMs(props);
  return (
    <p
      role="timer"
      aria-label={t("recorder.elapsed")}
      className="font-display text-display font-semibold tabular-nums"
    >
      {formatDuration(elapsed / 1000)}
    </p>
  );
}
