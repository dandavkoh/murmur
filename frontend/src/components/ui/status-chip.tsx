import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { components } from "../../lib/api-types";
import { cx } from "../../lib/cx";

type Tone = "neutral" | "primary" | "success" | "warning" | "danger" | "warm";
export type MeetingStatus = components["schemas"]["MeetingStatus"];

const TONE: Record<Tone, string> = {
  neutral: "[--tone:var(--color-muted)]",
  primary: "[--tone:var(--color-primary)]",
  success: "[--tone:var(--color-success)]",
  warning: "[--tone:var(--color-warning)]",
  danger: "[--tone:var(--color-danger)]",
  warm: "[--tone:var(--color-warm)]",
};

/** Tinted pill. Text keeps the base text colour (AA in both themes); the tone shows in dot, fill and ring. */
export function Badge({
  tone = "neutral",
  running = false,
  className,
  children,
}: {
  tone?: Tone;
  /** Shimmer sweep and pulsing dot for work in progress. */
  running?: boolean;
  className?: string;
  children: ReactNode;
}) {
  return (
    <span
      className={cx(
        "inline-flex min-h-7 items-center gap-2 rounded-full border border-(--tone)/35 bg-(--tone)/12 px-3 text-xs font-medium text-text",
        running && "shimmer",
        TONE[tone],
        className,
      )}
    >
      <span className="relative flex size-2">
        {running && (
          <span className="absolute inset-0 animate-aura rounded-full bg-(--tone) motion-reduce:hidden" />
        )}
        <span className="relative size-2 rounded-full bg-(--tone)" />
      </span>
      {children}
    </span>
  );
}

const STATUS_TONE: Record<MeetingStatus, { tone: Tone; running: boolean }> = {
  recording: { tone: "warm", running: true },
  uploading: { tone: "primary", running: true },
  queued: { tone: "neutral", running: false },
  transcribing: { tone: "primary", running: true },
  summarizing: { tone: "warning", running: true },
  done: { tone: "success", running: false },
  failed: { tone: "danger", running: false },
};

export function StatusChip({ status, className }: { status: MeetingStatus; className?: string }) {
  const { t } = useTranslation();
  return (
    <Badge className={className} {...STATUS_TONE[status]}>
      {t(`meetingStatus.${status}`)}
    </Badge>
  );
}
