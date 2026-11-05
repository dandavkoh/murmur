import { useWindowVirtualizer } from "@tanstack/react-virtual";
import { Search } from "lucide-react";
import { useDeferredValue, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { EmptyState } from "../../components/ui/empty-state";
import { Input } from "../../components/ui/input";
import { Skeleton } from "../../components/ui/skeleton";
import { SpeakerBadge } from "../../components/ui/speaker-badge";
import { cx } from "../../lib/cx";
import { formatDuration } from "../../lib/format";
import { speakerColor } from "../../lib/speaker-colors";
import { type SpeakerNames, speakerName } from "../../lib/speakers";
import type { Segment } from "./meeting-detail";

const ROW_ESTIMATE_PX = 88;
const ROW_OVERSCAN = 8;
const SETTLE_MS = 200;
// Sticky stack above the list: app bar (3.5rem) + audio player; the virtualizer needs it to scroll a row into view.
const SCROLL_PADDING_PX = 140;

/** Index of the segment playing at `time`: the last one that started, as long as it has not ended long ago. */
export function activeSegment(segments: readonly Segment[], time: number): number {
  let lo = 0;
  let hi = segments.length - 1;
  let found = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if ((segments[mid]?.start_s ?? 0) <= time) {
      found = mid;
      lo = mid + 1;
    } else hi = mid - 1;
  }
  return found;
}

interface TranscriptTabProps {
  segments: readonly Segment[] | undefined;
  isLoading: boolean;
  names: SpeakerNames;
  /** Playback position in seconds, null when there is no audio. */
  currentTime: number | null;
  onSeek: (seconds: number) => void;
  /** Set by a citation chip in the minutes: scroll to this segment (and mark it when there is no audio). */
  focus?: { idx: number; key: number } | null;
}

export function TranscriptTab({
  segments,
  isLoading,
  names,
  currentTime,
  onSeek,
  focus = null,
}: TranscriptTabProps) {
  const { t } = useTranslation();
  const [query, setQuery] = useState("");
  const needle = useDeferredValue(query.trim().toLocaleLowerCase());
  const listRef = useRef<HTMLOListElement>(null);

  const rows = useMemo(
    () =>
      (segments ?? []).filter(
        (s) =>
          !needle ||
          s.text.toLocaleLowerCase().includes(needle) ||
          (s.speaker != null && speakerName(s.speaker, names).toLocaleLowerCase().includes(needle)),
      ),
    [segments, needle, names],
  );
  const active = currentTime == null ? -1 : activeSegment(rows, currentTime);

  const virtualizer = useWindowVirtualizer({
    count: rows.length,
    estimateSize: () => ROW_ESTIMATE_PX,
    overscan: ROW_OVERSCAN,
    scrollMargin: listRef.current?.offsetTop ?? 0,
    scrollPaddingStart: SCROLL_PADDING_PX,
    getItemKey: (i) => rows[i]?.idx ?? i,
  });

  // Follow playback, but only while the current segment is off screen: never fight a reader who scrolls.
  const lastFollowed = useRef(-1);
  useEffect(() => {
    if (active < 0 || active === lastFollowed.current) return;
    lastFollowed.current = active;
    const range = virtualizer.range;
    if (range && active >= range.startIndex + 1 && active <= range.endIndex - 1) return;
    virtualizer.scrollToIndex(active, { align: "center" });
  }, [active, virtualizer]);

  // The list mounts with the tab, so wait one frame for its offset before scrolling.
  const handledFocus = useRef(-1);
  useEffect(() => {
    if (!focus || handledFocus.current === focus.key) return;
    const at = rows.findIndex((r) => r.idx === focus.idx);
    if (at < 0) return;
    // `rows` changes identity on re-renders, which cancels a pending frame: only mark it done once it ran.
    let settle: ReturnType<typeof setTimeout> | undefined;
    const frame = requestAnimationFrame(() => {
      handledFocus.current = focus.key;
      virtualizer.scrollToIndex(at, { align: "center" });
      // The rows on the way were only estimated; once they are measured the target has moved, so aim again.
      settle = setTimeout(() => {
        const row = listRef.current?.querySelector(`[data-index="${at}"]`);
        if (row) row.scrollIntoView({ block: "center" });
        else virtualizer.scrollToIndex(at, { align: "center" });
      }, SETTLE_MS);
    });
    return () => {
      cancelAnimationFrame(frame);
      clearTimeout(settle);
    };
  }, [focus, rows, virtualizer]);

  if (isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-16" />
        <Skeleton className="h-16" />
        <Skeleton className="h-16" />
      </div>
    );
  }
  if (!segments?.length) {
    return (
      <EmptyState title={t("transcript.empty.title")} description={t("transcript.empty.body")} />
    );
  }

  return (
    <div className="space-y-4">
      <div className="relative">
        <Search
          className="pointer-events-none absolute top-[2.35rem] left-3.5 size-4 text-muted"
          aria-hidden
        />
        <Input
          type="search"
          label={t("transcript.search")}
          value={query}
          maxLength={100}
          onChange={(e) => setQuery(e.target.value)}
          className="[&_input]:pl-10"
        />
      </div>
      {rows.length === 0 ? (
        <p className="py-8 text-center text-muted">{t("transcript.noMatches", { query })}</p>
      ) : (
        <ol
          ref={listRef}
          className="relative"
          style={{ height: virtualizer.getTotalSize() }}
          aria-label={t("transcript.label")}
        >
          {virtualizer.getVirtualItems().map((item) => {
            const seg = rows[item.index];
            if (!seg) return null;
            const prev = rows[item.index - 1];
            const newSpeaker = seg.speaker !== prev?.speaker;
            return (
              <li
                key={item.key}
                ref={virtualizer.measureElement}
                data-index={item.index}
                className="absolute top-0 left-0 w-full pb-1"
                style={{
                  transform: `translateY(${item.start - virtualizer.options.scrollMargin}px)`,
                }}
              >
                <Row
                  segment={seg}
                  showSpeaker={newSpeaker}
                  names={names}
                  isActive={currentTime == null ? seg.idx === focus?.idx : item.index === active}
                  canSeek={currentTime != null}
                  onSeek={onSeek}
                />
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}

function Row({
  segment,
  showSpeaker,
  names,
  isActive,
  canSeek,
  onSeek,
}: {
  segment: Segment;
  showSpeaker: boolean;
  names: SpeakerNames;
  isActive: boolean;
  canSeek: boolean;
  onSeek: (seconds: number) => void;
}) {
  const { t } = useTranslation();
  const label = segment.speaker;
  const time = formatDuration(segment.start_s);
  const body = (
    <>
      <span className="flex items-center gap-2">
        {showSpeaker && label != null ? (
          <>
            <SpeakerBadge label={label} className="size-6 text-xs" />
            <span className="text-sm font-semibold" style={{ color: speakerColor(label) }}>
              {speakerName(label, names)}
            </span>
          </>
        ) : null}
        <span className="ml-auto text-xs text-muted tabular-nums">{time}</span>
      </span>
      <span className="block text-base leading-relaxed">{segment.text}</span>
    </>
  );
  const classes = cx(
    "block w-full space-y-1 rounded-control border-l-4 px-3 py-2 text-left",
    isActive ? "border-primary bg-primary/10" : "border-transparent",
  );
  // Without audio the row is plain text: a button that does nothing would only confuse.
  if (!canSeek) return <div className={classes}>{body}</div>;
  return (
    <button
      type="button"
      title={t("transcript.jump", { time })}
      aria-current={isActive || undefined}
      onClick={() => onSeek(segment.start_s)}
      className={cx(
        classes,
        "min-h-11 transition-colors hover:bg-surface-2 focus-visible:outline-2",
      )}
    >
      {body}
    </button>
  );
}
