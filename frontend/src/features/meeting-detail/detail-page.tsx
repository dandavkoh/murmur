import { Pencil, Users } from "lucide-react";
import { type FormEvent, type KeyboardEvent, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams, useSearchParams } from "react-router";
import { Button } from "../../components/ui/button";
import { EmptyState } from "../../components/ui/empty-state";
import { Skeleton } from "../../components/ui/skeleton";
import { StatusChip } from "../../components/ui/status-chip";
import { useToast } from "../../components/ui/toast";
import { ApiError } from "../../lib/api";
import { cx } from "../../lib/cx";
import { formatDate, formatDuration } from "../../lib/format";
import { type Meeting, useRenameMeeting } from "../meetings/meetings";
import { SharedBy } from "../meetings/shared-by";
import { SummaryView } from "../summary/summary-view";
import { useConfig } from "../upload/use-file-upload";
import { AudioBar } from "./audio-bar";
import {
  hasTranscript,
  useMeeting,
  useMeetingEvents,
  useSpeakerNames,
  useSpeakers,
  useTranscript,
} from "./meeting-detail";
import { ShareSheet } from "./share-sheet";
import { SpeakersTab } from "./speakers-tab";
import { StatusTimeline } from "./status-timeline";
import { TranscriptTab } from "./transcript-tab";

const TABS = ["protocol", "transcript", "speakers"] as const;
type Tab = (typeof TABS)[number];
/** Viewers of a shared meeting cannot rename speakers, so they do not get that tab. */
const VIEWER_TABS: readonly Tab[] = ["protocol", "transcript"];
const TITLE_MAX = 200;

export function MeetingDetailPage() {
  const { t } = useTranslation();
  const { id = "" } = useParams();
  const { data: meeting, error, isPending } = useMeeting(id);
  useMeetingEvents(id, meeting?.status);

  if (isPending) return <Skeleton className="h-40" />;
  if (error || !meeting) {
    return (
      <EmptyState
        title={t("detail.notFound.title")}
        description={error instanceof ApiError ? error.userMessage : t("errors.unknown")}
        action={
          <Link to="/" className="font-semibold text-primary underline">
            {t("detail.notFound.back")}
          </Link>
        }
      />
    );
  }
  return <Detail meeting={meeting} />;
}

function Detail({ meeting }: { meeting: Meeting }) {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const requested = params.get("tab");
  const viewer = meeting.role === "viewer";
  const tabs: readonly Tab[] = viewer ? VIEWER_TABS : TABS;
  const tab: Tab = tabs.find((x) => x === requested) ?? "protocol";
  const ready = hasTranscript(meeting.status);
  const transcript = useTranscript(meeting.id, ready);
  const speakers = useSpeakers(meeting.id, ready);
  const names = useSpeakerNames(meeting.id, ready);

  const audio = useRef<HTMLAudioElement>(null);
  const [time, setTime] = useState(0);
  const audioGone = meeting.audio_deleted_at != null;
  const [focus, setFocus] = useState<{ idx: number; key: number } | null>(null);
  const starts = useMemo(
    () => new Map((transcript.data ?? []).map((s) => [s.idx, s.start_s])),
    [transcript.data],
  );
  const seek = (seconds: number) => {
    const el = audio.current;
    if (!el) return;
    el.currentTime = seconds;
    void el.play().catch(() => {}); // autoplay can be refused; the seek itself already worked
    setTime(seconds);
  };

  // A citation chip: show the passage in the transcript and, if the audio still exists, play it.
  const jump = (idx: number) => {
    const start = starts.get(idx);
    if (start == null) return;
    setParams({ tab: "transcript" }, { replace: true });
    setFocus({ idx, key: Date.now() });
    if (!audioGone) seek(start);
  };

  const onTabKey = (e: KeyboardEvent<HTMLButtonElement>) => {
    const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    const next = tabs[(tabs.indexOf(tab) + step + tabs.length) % tabs.length] ?? tab;
    setParams({ tab: next }, { replace: true });
    document.getElementById(`tab-${next}`)?.focus();
  };

  return (
    <div className="space-y-4">
      <Header meeting={meeting} />
      {meeting.status !== "done" && <StatusTimeline meeting={meeting} />}
      {ready && (
        <AudioBar meetingId={meeting.id} audioRef={audio} deleted={audioGone} onTime={setTime} />
      )}

      <div
        role="tablist"
        aria-label={t("detail.tabs")}
        className="flex gap-1 rounded-control bg-surface-2 p-1"
      >
        {tabs.map((x) => (
          <button
            key={x}
            id={`tab-${x}`}
            type="button"
            role="tab"
            aria-selected={tab === x}
            aria-controls={`panel-${x}`}
            tabIndex={tab === x ? 0 : -1}
            onClick={() => setParams({ tab: x }, { replace: true })}
            onKeyDown={onTabKey}
            className={cx(
              "min-h-11 flex-1 rounded-control px-3 text-sm font-semibold transition-colors focus-visible:outline-2",
              tab === x ? "bg-surface text-text shadow-card" : "text-muted hover:text-text",
            )}
          >
            {t(`detail.tab.${x}`)}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
        {tab === "protocol" &&
          (meeting.status === "done" ? (
            <SummaryView
              meetingId={meeting.id}
              title={meeting.title}
              names={names}
              starts={starts}
              onJump={jump}
              readOnly={viewer}
            />
          ) : (
            <NotYet />
          ))}
        {tab === "transcript" &&
          (ready ? (
            <TranscriptTab
              segments={transcript.data}
              isLoading={transcript.isPending}
              names={names}
              currentTime={audioGone ? null : time}
              onSeek={seek}
              focus={focus}
            />
          ) : (
            <NotYet />
          ))}
        {tab === "speakers" &&
          !viewer &&
          (ready ? (
            <SpeakersTab
              meetingId={meeting.id}
              speakers={speakers.data}
              segments={transcript.data}
              isLoading={speakers.isPending}
              onListen={audioGone ? null : seek}
            />
          ) : (
            <NotYet />
          ))}
      </div>
    </div>
  );
}

const NotYet = () => {
  const { t } = useTranslation();
  return <p className="py-8 text-center text-muted">{t("detail.notYet")}</p>;
};

function Header({ meeting }: { meeting: Meeting }) {
  const { t } = useTranslation();
  const toast = useToast();
  const rename = useRenameMeeting();
  const config = useConfig();
  const viewer = meeting.role === "viewer";
  const [editing, setEditing] = useState(false);
  const [sharing, setSharing] = useState(false);
  const [title, setTitle] = useState(meeting.title);

  const save = (e: FormEvent) => {
    e.preventDefault();
    const next = title.trim();
    if (!next || next === meeting.title) return setEditing(false);
    rename.mutate(
      { id: meeting.id, title: next },
      {
        onSuccess: () => setEditing(false),
        onError: (err) =>
          toast(err instanceof ApiError ? err.userMessage : t("errors.unknown"), "danger"),
      },
    );
  };

  return (
    <header className="space-y-2">
      {editing ? (
        <form onSubmit={save} className="flex items-center gap-2">
          <input
            // biome-ignore lint/a11y/noAutofocus: focus follows the user's tap on the edit button
            autoFocus
            aria-label={t("meetings.titleLabel")}
            value={title}
            maxLength={TITLE_MAX}
            onChange={(e) => setTitle(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && setEditing(false)}
            className="min-h-11 min-w-0 flex-1 rounded-control border border-border bg-surface-2 px-4 font-display text-xl font-semibold focus-visible:outline-2"
          />
          <Button type="submit" loading={rename.isPending}>
            {t("meetings.save")}
          </Button>
        </form>
      ) : (
        <div className="flex items-center gap-1">
          <h1 className="min-w-0 flex-1 break-words font-display text-2xl font-semibold">
            {meeting.title}
          </h1>
          {!viewer && config.data?.sharing_enabled && (
            <button
              type="button"
              aria-label={t("share.open")}
              onClick={() => setSharing(true)}
              className="grid size-11 shrink-0 place-items-center rounded-full text-muted transition-colors hover:bg-surface-2 hover:text-text"
            >
              <Users className="size-4" aria-hidden />
            </button>
          )}
          {!viewer && (
            <button
              type="button"
              aria-label={t("meetings.rename")}
              onClick={() => {
                setTitle(meeting.title);
                setEditing(true);
              }}
              className="grid size-11 shrink-0 place-items-center rounded-full text-muted transition-colors hover:bg-surface-2 hover:text-text"
            >
              <Pencil className="size-4" aria-hidden />
            </button>
          )}
        </div>
      )}
      {!viewer && (
        <ShareSheet meetingId={meeting.id} open={sharing} onClose={() => setSharing(false)} />
      )}
      <p className="flex flex-wrap items-center gap-x-3 gap-y-2 text-sm text-muted">
        {viewer && <SharedBy name={meeting.owner_name} />}
        <span>{formatDate(meeting.created_at)}</span>
        {meeting.duration_s != null && (
          <span className="tabular-nums">{formatDuration(meeting.duration_s)}</span>
        )}
        <StatusChip status={meeting.status} />
      </p>
    </header>
  );
}
