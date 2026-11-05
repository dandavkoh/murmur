import { ChevronDown } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { cx } from "../../lib/cx";
import { speakerColor } from "../../lib/speaker-colors";
import { type LiveEvent, subscribeLive } from "../../lib/sse";

const VISIBLE_SEGMENTS = 8; // a recording can run for hours; the ticker shows the latest lines only

/** Collapsible live transcript fed by the meeting's SSE stream. A preview: the final text comes later. */
export function LiveTranscript({ meetingId }: { meetingId: string }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(true);
  const [live, setLive] = useState<LiveEvent | null>(null);
  const [lost, setLost] = useState(false);
  const boxRef = useRef<HTMLDivElement>(null);

  useEffect(() => subscribeLive(meetingId, setLive, () => setLost(true)), [meetingId]);
  // biome-ignore lint/correctness/useExhaustiveDependencies: `live` is the trigger, scroll when text arrives
  useEffect(() => {
    // Scroll only the box (not the page), and only if the reader is at the bottom already.
    const box = boxRef.current;
    if (box && box.scrollHeight - box.scrollTop - box.clientHeight < 80)
      box.scrollTop = box.scrollHeight;
  }, [open, live]);

  const segments = live?.segments.slice(-VISIBLE_SEGMENTS) ?? [];
  const empty = segments.length === 0 && !live?.buffer;

  return (
    <section className="rounded-card border border-border bg-surface/70 backdrop-blur-xl">
      <h2>
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
          className="flex min-h-12 w-full items-center justify-between gap-3 px-4 text-left font-semibold"
        >
          {t("recorder.live.title")}
          <ChevronDown
            className={cx("size-5 text-muted transition-transform", open && "rotate-180")}
            aria-hidden
          />
        </button>
      </h2>
      {open && (
        <div
          ref={boxRef}
          className="max-h-56 space-y-2 overflow-y-auto px-4 pb-4 text-sm"
          aria-live="off"
        >
          {(lost || live?.state === "degraded") && (
            <p role="status" className="rounded-control bg-warning/15 px-3 py-2 text-warning">
              {t("recorder.live.degraded")}
            </p>
          )}
          {empty && !lost && live?.state !== "degraded" && (
            <p className="text-muted">{t("recorder.live.empty")}</p>
          )}
          {segments.map((s) => (
            <p key={`${s.part}-${s.start_s}`}>
              {s.speaker && (
                <span className="mr-2 font-semibold" style={{ color: speakerColor(s.speaker) }}>
                  {s.speaker}
                </span>
              )}
              {s.text}
            </p>
          ))}
          {live?.buffer && <p className="text-muted italic">{live.buffer}</p>}
        </div>
      )}
    </section>
  );
}
