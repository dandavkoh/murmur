import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";
import { Button } from "../../components/ui/button";
import { Dialog } from "../../components/ui/modal";
import { formatDuration } from "../../lib/format";
import { useRecorder } from "./use-recorder";

/** After a reload: offers to continue or finish a recording that was not completed. */
export function ResumeDialog() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { state, controller } = useRecorder();
  const [dismissed, setDismissed] = useState<ReadonlySet<string>>(new Set());
  const [busy, setBusy] = useState(false);
  // Keyed by meeting: a confirmation armed for one recording never carries over to the next.
  const [confirmFor, setConfirmFor] = useState<string | null>(null);

  const session = state.orphans.find((o) => !dismissed.has(o.meetingId));
  const status = session && state.uploads[session.meetingId];
  const stalled = status?.stall;
  const canContinue = session?.phase === "recording";

  const close = () => {
    if (!session) return;
    setDismissed((d) => new Set(d).add(session.meetingId));
    setConfirmFor(null);
  };

  const finish = async () => {
    if (!session) return;
    setBusy(true);
    try {
      const id = await controller.finalize(session.meetingId);
      if (id) navigate(`/m/${id}`);
    } finally {
      setBusy(false);
    }
  };

  const resume = async () => {
    if (!session) return;
    setBusy(true);
    try {
      await controller.continueRecording(session.meetingId);
      if (controller.getSnapshot().phase === "recording") navigate("/record");
    } finally {
      setBusy(false);
    }
  };

  const discard = async () => {
    if (!session) return;
    if (confirmFor !== session.meetingId) return setConfirmFor(session.meetingId);
    await controller.discard(session.meetingId);
    setConfirmFor(null);
  };

  return (
    <Dialog
      open={!!session}
      onClose={close}
      title={t("recorder.resumeDialog.title")}
      description={
        session
          ? session.elapsedMs > 0
            ? t("recorder.resumeDialog.body", {
                title: session.title || t("recorder.resumeDialog.untitled"),
                duration: formatDuration(session.elapsedMs / 1000),
              })
            : t("recorder.resumeDialog.bodyUnknown", {
                title: session.title || t("recorder.resumeDialog.untitled"),
              })
          : undefined
      }
    >
      <div className="space-y-3 pb-4">
        {status && status.pending > 0 && !stalled && (
          <p role="status" className="text-sm text-muted">
            {t("recorder.resumeDialog.pending", { count: status.pending })}
          </p>
        )}
        {stalled && (
          <p role="alert" className="text-sm text-warning">
            {t(`recorder.stalled.${stalled}`)}
          </p>
        )}
        <div className="flex flex-col gap-2">
          {canContinue && (
            <Button onClick={resume} disabled={busy} data-autofocus>
              {t("recorder.resumeDialog.continue")}
            </Button>
          )}
          <Button
            variant={canContinue ? "ghost" : "primary"}
            onClick={finish}
            loading={busy}
            data-autofocus={canContinue ? undefined : true}
          >
            {t("recorder.resumeDialog.finish")}
          </Button>
          {(stalled === "rejected" || stalled === "gap") && (
            <Button variant="danger" onClick={discard} disabled={busy}>
              {confirmFor === session?.meetingId
                ? t("recorder.resumeDialog.discardConfirm")
                : t("recorder.resumeDialog.discard")}
            </Button>
          )}
        </div>
      </div>
    </Dialog>
  );
}
