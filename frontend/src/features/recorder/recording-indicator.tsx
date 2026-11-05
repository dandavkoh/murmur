import { useTranslation } from "react-i18next";
import { Link, useLocation } from "react-router";
import { cx } from "../../lib/cx";
import { formatDuration } from "../../lib/format";
import { useElapsedMs, useRecorder } from "./use-recorder";

/** Pill below the app bar on every page but /record: a running recording must never be forgotten. */
export function RecordingIndicator() {
  const { t } = useTranslation();
  const { pathname } = useLocation();
  const { state } = useRecorder();
  const elapsed = useElapsedMs(state);
  const { phase } = state;
  if (phase === "idle" || phase === "starting" || pathname === "/record") return null;

  const label = {
    recording: t("recorder.recording"),
    paused: t("recorder.paused"),
    interrupted: t("recorder.interrupted.title"),
    finishing: t("recorder.finishing"),
  }[phase];
  const running = phase === "recording";

  return (
    <div className="pointer-events-none sticky top-[calc(3.5rem+env(safe-area-inset-top))] z-10 flex justify-center px-4 pt-2">
      <Link
        to="/record"
        aria-label={t("recorder.indicator.open")}
        className="pointer-events-auto inline-flex min-h-11 items-center gap-2.5 rounded-full border border-warm/40 bg-surface/90 px-4 text-sm font-medium shadow-glow-warm backdrop-blur-xl"
      >
        <span
          aria-hidden
          className={cx(
            "size-2.5 rounded-full",
            running ? "animate-pulse bg-danger motion-reduce:animate-none" : "bg-warning",
          )}
        />
        {label}
        <span className="tabular-nums text-muted">{formatDuration(elapsed / 1000)}</span>
      </Link>
    </div>
  );
}
