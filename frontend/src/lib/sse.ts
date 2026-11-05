/**
 * Payload of the `live` event of GET /meetings/{id}/events (architecture.md §5).
 * Server-sent events are not part of the OpenAPI schema, so this one shape is written by hand.
 */
export interface LiveSegment {
  part: number;
  start_s: number;
  end_s: number;
  speaker: string | null;
  text: string;
}

export interface LiveEvent {
  state: "ok" | "degraded";
  segments: LiveSegment[];
  /** Text that is not confirmed yet and may still change. */
  buffer: string;
}

/**
 * Subscribes to the live transcript of a meeting and returns the unsubscribe function.
 * EventSource reconnects by itself; the server replays the latest snapshot after a reconnect.
 */
export function subscribeLive(
  meetingId: string,
  onLive: (e: LiveEvent) => void,
  onClosed: () => void,
): () => void {
  const source = new EventSource(`/api/meetings/${encodeURIComponent(meetingId)}/events`);
  // Transient errors reconnect on their own; CLOSED means the browser gave up (401, 404).
  source.onerror = () => source.readyState === EventSource.CLOSED && onClosed();
  source.addEventListener("live", (e) => {
    try {
      onLive(JSON.parse((e as MessageEvent<string>).data) as LiveEvent);
    } catch {
      // A malformed frame is skipped; the next event carries the full state anyway.
    }
  });
  return () => source.close();
}
