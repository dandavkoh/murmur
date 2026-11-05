import { Ellipsis } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { Card } from "../../components/ui/card";
import { StatusChip } from "../../components/ui/status-chip";
import { formatDate, formatDuration } from "../../lib/format";
import { isProcessing, type Meeting } from "./meetings";

interface MeetingCardProps {
  meeting: Meeting;
  onOpenMenu: (meeting: Meeting) => void;
}

export function MeetingCard({ meeting, onOpenMenu }: MeetingCardProps) {
  const { t } = useTranslation();
  const processing = isProcessing(meeting);
  return (
    // Long-press on touch devices fires `contextmenu`; it opens the same menu as the button.
    <Card
      interactive
      className="relative p-0"
      onContextMenu={(e) => {
        e.preventDefault();
        onOpenMenu(meeting);
      }}
    >
      <Link
        to={`/m/${meeting.id}`}
        className="flex min-h-11 flex-col gap-2 rounded-card p-4 pr-16 focus-visible:outline-2"
      >
        <span className="truncate font-display text-heading font-semibold">{meeting.title}</span>
        <span className="flex flex-wrap items-center gap-x-3 gap-y-2 text-sm text-muted">
          <span>{formatDate(meeting.created_at)}</span>
          {meeting.duration_s != null && (
            <span className="tabular-nums">{formatDuration(meeting.duration_s)}</span>
          )}
          <StatusChip status={meeting.status} />
        </span>
        {processing && (
          <span
            role="progressbar"
            aria-label={t("meetings.progress")}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round(meeting.progress * 100)}
            className="h-1 overflow-hidden rounded-full bg-border"
          >
            <span
              className="block h-full origin-left rounded-full bg-aurora transition-transform duration-500"
              style={{ transform: `scaleX(${Math.min(1, Math.max(0.03, meeting.progress))})` }}
            />
          </span>
        )}
      </Link>
      <button
        type="button"
        aria-label={t("meetings.actionsFor", { title: meeting.title })}
        onClick={() => onOpenMenu(meeting)}
        className="absolute top-2 right-2 grid size-11 place-items-center rounded-full text-muted transition-colors hover:bg-surface-2 hover:text-text"
      >
        <Ellipsis className="size-5" aria-hidden />
      </button>
    </Card>
  );
}
