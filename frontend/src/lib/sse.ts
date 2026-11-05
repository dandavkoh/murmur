import type { components } from "./api-types";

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

/** Payload of the `status` event: sent first as a snapshot, then on every change. */
export interface StatusEvent {
  status: components["schemas"]["MeetingStatus"];
  progress: number;
  status_detail: string | null;
  error: string | null;
}

/**
 * Subscribes to the events of a meeting and returns the unsubscribe function.
 * EventSource reconnects by itself; the server replays the latest snapshot after a reconnect.
 */
export function subscribeEvents(
  meetingId: string,
  handlers: {
    onLive?: (e: LiveEvent) => void;
    onStatus?: (e: StatusEvent) => void;
    onClosed: () => void;
  },
): () => void {
  const source = new EventSource(`/api/meetings/${encodeURIComponent(meetingId)}/events`);
  // Transient errors reconnect on their own; CLOSED means the browser gave up (401, 404).
  source.onerror = () => source.readyState === EventSource.CLOSED && handlers.onClosed();
  const listen = <T>(name: string, handler: ((e: T) => void) | undefined) =>
    handler &&
    source.addEventListener(name, (e) => {
      try {
        handler(JSON.parse((e as MessageEvent<string>).data) as T);
      } catch {
        // A malformed frame is skipped; the next event carries the full state anyway.
      }
    });
  listen("live", handlers.onLive);
  listen("status", handlers.onStatus);
  return () => source.close();
}

export const subscribeLive = (
  meetingId: string,
  onLive: (e: LiveEvent) => void,
  onClosed: () => void,
) => subscribeEvents(meetingId, { onLive, onClosed });
