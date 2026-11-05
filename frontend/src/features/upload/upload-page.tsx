import { FileAudio, Upload } from "lucide-react";
import { type DragEvent, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";
import { Button } from "../../components/ui/button";
import { Card } from "../../components/ui/card";
import { Input } from "../../components/ui/input";
import { Dialog } from "../../components/ui/modal";
import { ProgressRing } from "../../components/ui/progress-ring";
import { Badge } from "../../components/ui/status-chip";
import { cx } from "../../lib/cx";
import { formatBytes } from "../../lib/format";
import { ACCEPT, type FileProblem, titleFromName, validateFile } from "./file-upload";
import { useConfig, useFileUpload } from "./use-file-upload";

const MB = 1024 * 1024;

export function UploadPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { state, controller } = useFileUpload();
  const config = useConfig();
  const maxMb = config.data?.max_upload_mb;

  const inputRef = useRef<HTMLInputElement>(null);
  /** Set when the picker was opened to continue an unfinished upload. */
  const resumeTarget = useRef<string | null>(null);
  const [picked, setPicked] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [problem, setProblem] = useState<FileProblem | null>(null);
  const [dragging, setDragging] = useState(false);
  const [confirmCancel, setConfirmCancel] = useState(false);

  const { phase, doneId } = state;
  const active = phase !== "idle" && phase !== "done";

  useEffect(() => {
    void controller.init();
  }, [controller]);

  useEffect(() => {
    if (!doneId) return;
    controller.reset();
    navigate(`/m/${doneId}`);
  }, [doneId, controller, navigate]);

  // Closing the tab pauses an upload; it can be continued, but the user should know before it happens.
  useEffect(() => {
    if (phase !== "uploading" && phase !== "finishing") return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [phase]);

  const choose = (file: File | undefined) => {
    if (!file) return;
    const target = resumeTarget.current;
    resumeTarget.current = null;
    if (target) return void controller.resumeWith(file, target);
    const found = validateFile(file, maxMb);
    setProblem(found);
    setPicked(found ? null : file);
    setTitle(found ? "" : titleFromName(file.name));
  };

  const openPicker = (resumeId?: string) => {
    resumeTarget.current = resumeId ?? null;
    controller.dismissError();
    inputRef.current?.click();
  };

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    if (!active) choose(e.dataTransfer.files[0]);
  };

  const start = () => {
    if (!picked) return;
    void controller.start(picked, title);
    setPicked(null);
  };

  const current = state.current;
  const sizeText = (bytes: number) => formatBytes(bytes);

  return (
    <section className="flex flex-col gap-5">
      <h1 className="font-display text-title font-semibold">{t("pages.upload")}</h1>

      {/* One picker for every path: new file, another file, continuing an unfinished upload. */}
      <input
        ref={inputRef}
        type="file"
        accept={ACCEPT}
        className="sr-only"
        tabIndex={-1}
        aria-hidden
        onChange={(e) => {
          choose(e.target.files?.[0]);
          e.target.value = ""; // the same file may be chosen again
        }}
      />

      {state.error && (
        <div
          role="alert"
          className="space-y-3 rounded-card border border-danger/40 bg-danger/10 p-4"
        >
          <p>{t(`upload.errors.${state.error}`)}</p>
          <Button variant="ghost" onClick={() => controller.dismissError()}>
            {t("ui.dismiss")}
          </Button>
        </div>
      )}

      {active && current && (
        <Card className="flex flex-col items-center gap-4 text-center">
          <ProgressRing value={state.progress} label={t("upload.progress")} size={112} stroke={8}>
            {Math.floor(state.progress * 100)}%
          </ProgressRing>
          <div className="min-w-0 max-w-full">
            <p className="flex items-center justify-center gap-2 font-semibold">
              <FileAudio className="size-5 shrink-0 text-primary" aria-hidden />
              <span className="truncate">{current.name}</span>
            </p>
            <p className="mt-1 text-sm text-muted tabular-nums" role="status">
              {t("upload.sent", {
                done: sizeText(Math.min(current.size, state.progress * current.size)),
                total: sizeText(current.size),
              })}
            </p>
            <p className="mt-1 text-sm text-muted">
              {phase === "finishing"
                ? t("upload.finishing")
                : phase === "paused"
                  ? t("upload.paused")
                  : t("upload.uploading")}
            </p>
          </div>

          <UploadBadge status={state.status} />

          <div className="flex w-full flex-col gap-2 sm:flex-row sm:justify-center">
            {phase === "uploading" && (
              <Button variant="ghost" onClick={() => controller.pause()}>
                {t("upload.pause")}
              </Button>
            )}
            {phase === "paused" && (
              <Button onClick={() => void controller.resume()}>{t("upload.continue")}</Button>
            )}
            {phase !== "finishing" && phase !== "starting" && (
              <Button variant="ghost" onClick={() => setConfirmCancel(true)}>
                {t("upload.cancel")}
              </Button>
            )}
          </div>
          <p className="text-sm text-muted">{t("upload.keepOpen")}</p>
        </Card>
      )}

      {phase === "starting" && !current && (
        <p role="status" className="text-center text-muted">
          {t("upload.uploading")}
        </p>
      )}

      {phase === "idle" && state.pending.length > 0 && (
        <div className="space-y-3">
          <h2 className="font-semibold">{t("upload.pending.title")}</h2>
          {state.pending.map((rec) => (
            <Card key={rec.meetingId} className="space-y-3">
              <p className="text-sm">
                {t("upload.pending.body", { name: rec.name, size: sizeText(rec.size) })}
              </p>
              <div className="flex flex-col gap-2 sm:flex-row">
                <Button onClick={() => openPicker(rec.meetingId)}>
                  {t("upload.pending.select")}
                </Button>
                <Button variant="ghost" onClick={() => void controller.discard(rec.meetingId)}>
                  {t("upload.pending.discard")}
                </Button>
              </div>
            </Card>
          ))}
        </div>
      )}

      {phase === "idle" && !picked && (
        // biome-ignore lint/a11y/noStaticElementInteractions: the drop target only adds drag & drop; the button inside does the same by keyboard and touch
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          className={cx(
            "flex flex-col items-center gap-3 rounded-card border-2 border-dashed p-8 text-center transition-colors",
            dragging ? "border-primary bg-primary/10" : "border-border bg-surface",
          )}
        >
          <Upload className="size-10 text-primary" aria-hidden />
          <p className="font-semibold">{t("upload.dropTitle")}</p>
          <p className="text-sm text-muted">{t("upload.dropHint")}</p>
          <Button size="lg" onClick={() => openPicker()}>
            {t("upload.choose")}
          </Button>
          <p className="text-xs text-muted">
            {maxMb === undefined
              ? t("upload.limitUnknown")
              : t("upload.limit", { size: sizeText(maxMb * MB) })}
          </p>
          {problem && (
            <p role="alert" className="text-sm text-danger">
              {t(`upload.problems.${problem}`, { size: sizeText((maxMb ?? 0) * MB) })}
            </p>
          )}
        </div>
      )}

      {phase === "idle" && picked && (
        <Card className="space-y-4">
          <p className="flex items-center gap-2 font-semibold">
            <FileAudio className="size-5 shrink-0 text-primary" aria-hidden />
            <span className="truncate">{picked.name}</span>
            <span className="shrink-0 text-sm font-normal text-muted tabular-nums">
              {sizeText(picked.size)}
            </span>
          </p>
          <Input
            label={t("upload.titleLabel")}
            hint={t("upload.titleHint")}
            value={title}
            maxLength={200}
            onChange={(e) => setTitle(e.target.value)}
          />
          <div className="flex flex-col gap-2 sm:flex-row">
            <Button size="lg" onClick={start}>
              {t("upload.start")}
            </Button>
            <Button variant="ghost" size="lg" onClick={() => openPicker()}>
              {t("upload.change")}
            </Button>
          </div>
        </Card>
      )}

      <Dialog
        open={confirmCancel && active}
        onClose={() => setConfirmCancel(false)}
        title={t("upload.cancelTitle")}
        description={t("upload.cancelBody")}
      >
        <div className="flex flex-col gap-2 pb-4">
          <Button
            variant="danger"
            onClick={() => {
              setConfirmCancel(false);
              if (current) void controller.discard(current.meetingId);
            }}
          >
            {t("upload.cancelConfirm")}
          </Button>
          <Button variant="ghost" onClick={() => setConfirmCancel(false)} data-autofocus>
            {t("upload.cancelKeep")}
          </Button>
        </div>
      </Dialog>
    </section>
  );
}

function UploadBadge({ status }: { status: { state: string; stall?: string } | null }) {
  const { t } = useTranslation();
  if (status?.stall) {
    return (
      <Badge tone="danger">
        {t(`upload.stalled.${status.stall as "auth" | "rejected" | "gap"}`)}
      </Badge>
    );
  }
  if (status?.state === "offline" || status?.state === "retrying") {
    return <Badge tone="warning">{t(`upload.status.${status.state}`)}</Badge>;
  }
  return null;
}
