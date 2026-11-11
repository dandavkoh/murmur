import { Check, Circle, TriangleAlert } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Button } from "../../components/ui/button";
import { Card } from "../../components/ui/card";
import { useToast } from "../../components/ui/toast";
import { ApiError } from "../../lib/api";
import { cx } from "../../lib/cx";
import type { Meeting } from "../meetings/meetings";
import { useRetryMeeting } from "./meeting-detail";

const STEPS = ["uploaded", "transcribing", "speakers", "summarizing", "done"] as const;

/** Index of the step that is running now; steps before it are done, `STEPS.length` means all done. */
const CURRENT: Record<Meeting["status"], number> = {
  recording: 0,
  uploading: 0,
  queued: 1,
  transcribing: 1,
  // Speakers are told apart while transcribing; the LLM then suggests names and writes the minutes.
  summarizing: 3,
  done: STEPS.length,
  failed: 1, // the backend does not say where it failed; only "uploaded" is certain
};

/** Where the pipeline is. The meeting prop is kept live by useMeetingEvents; failed offers a retry. */
export function StatusTimeline({ meeting }: { meeting: Meeting }) {
  const { t } = useTranslation();
  const toast = useToast();
  const retry = useRetryMeeting(meeting.id);
  const failed = meeting.status === "failed";
  const current = CURRENT[meeting.status];

  return (
    <Card aria-live="polite" className="space-y-4">
      <ol aria-label={t("timeline.label")} className="space-y-3">
        {STEPS.map((step, i) => {
          const done = i < current;
          const active = i === current && !failed;
          const blocked = failed && i === current;
          return (
            <li key={step} aria-current={active ? "step" : undefined} className="flex gap-3">
              <span
                className={cx(
                  "mt-0.5 grid size-6 shrink-0 place-items-center rounded-full border",
                  done && "border-success bg-success/15 text-success",
                  active && "border-primary bg-primary/15 text-primary",
                  blocked && "border-danger bg-danger/15 text-danger",
                  !done && !active && !blocked && "border-border text-muted",
                )}
              >
                {done ? (
                  <Check className="size-3.5" aria-hidden />
                ) : blocked ? (
                  <TriangleAlert className="size-3.5" aria-hidden />
                ) : (
                  <Circle
                    className={cx("size-2 fill-current", active && "animate-pulse")}
                    aria-hidden
                  />
                )}
              </span>
              <div className="min-w-0 flex-1">
                <p className={cx("text-sm", active ? "font-semibold" : !done && "text-muted")}>
                  {t(`timeline.${step}`)}
                </p>
                {active && meeting.status_detail && (
                  <p className="text-sm text-muted">{meeting.status_detail}</p>
                )}
                {active && meeting.progress > 0 && (
                  <span
                    role="progressbar"
                    aria-label={t("meetings.progress")}
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={Math.round(meeting.progress * 100)}
                    className="mt-2 block h-1 overflow-hidden rounded-full bg-border"
                  >
                    <span
                      className="block h-full origin-left rounded-full bg-aurora transition-transform duration-500 motion-reduce:transition-none"
                      style={{ transform: `scaleX(${Math.min(1, meeting.progress)})` }}
                    />
                  </span>
                )}
              </div>
            </li>
          );
        })}
      </ol>
      {failed && (
        <div
          role="alert"
          className="space-y-3 rounded-control border border-danger/40 bg-danger/10 p-3"
        >
          <p className="text-sm font-semibold">{t("timeline.failed")}</p>
          {meeting.error && <p className="text-sm text-muted">{meeting.error}</p>}
          {meeting.role !== "viewer" && (
            <Button
              loading={retry.isPending}
              onClick={() =>
                retry.mutate(undefined, {
                  onError: (e) =>
                    toast(e instanceof ApiError ? e.userMessage : t("errors.unknown"), "danger"),
                })
              }
            >
              {t("timeline.retry")}
            </Button>
          )}
        </div>
      )}
    </Card>
  );
}
