import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo } from "react";
import { api } from "../../lib/api";
import type { components } from "../../lib/api-types";
import { namesOf, type SpeakerNames } from "../../lib/speakers";
import { subscribeEvents } from "../../lib/sse";
import { MEETING_KEY, MEETINGS_KEY, type Meeting } from "../meetings/meetings";
import { summaryKey } from "../summary/summary";

export type Segment = components["schemas"]["SegmentOut"];
export type Speaker = components["schemas"]["SpeakerOut"];
type DirectoryHit = components["schemas"]["DirectoryHit"];

const transcriptKey = (id: string) => ["transcript", id] as const;
const speakersKey = (id: string) => ["speakers", id] as const;

export function useMeeting(id: string) {
  return useQuery({
    queryKey: [...MEETING_KEY, id],
    queryFn: () => api<Meeting>(`/meetings/${id}`),
  });
}

/**
 * Keeps the cached meeting live while it is not finished. The server sends a snapshot first, so a
 * reopened page shows the true state at once, then every change. Transcript and speakers are
 * refetched whenever the status moves, because each step of the pipeline adds data.
 * A finished meeting does not change any more: no open connection.
 */
export function useMeetingEvents(id: string, status: Meeting["status"] | undefined) {
  const qc = useQueryClient();
  const live = status !== undefined && status !== "done";
  useEffect(() => {
    if (!live) return;
    const key = [...MEETING_KEY, id];
    return subscribeEvents(id, {
      onStatus: (e) => {
        const before = qc.getQueryData<Meeting>(key);
        if (!before) return;
        qc.setQueryData<Meeting>(key, { ...before, ...e });
        if (before.status !== e.status) {
          void qc.invalidateQueries({ queryKey: transcriptKey(id) });
          void qc.invalidateQueries({ queryKey: speakersKey(id) });
          void qc.invalidateQueries({ queryKey: summaryKey(id) });
          void qc.invalidateQueries({ queryKey: MEETINGS_KEY });
          // duration_s, language and finished_at arrive with the status change, not in the event.
          void qc.invalidateQueries({ queryKey: key });
        }
      },
      onClosed: () => void qc.invalidateQueries({ queryKey: key }),
    });
  }, [id, live, qc]);
}

const HAS_TRANSCRIPT: ReadonlySet<Meeting["status"]> = new Set(["summarizing", "done"]);

export const hasTranscript = (status: Meeting["status"]) => HAS_TRANSCRIPT.has(status);

export function useTranscript(id: string, enabled: boolean) {
  return useQuery({
    queryKey: transcriptKey(id),
    queryFn: () => api<Segment[]>(`/meetings/${id}/transcript`),
    enabled,
  });
}

export function useSpeakers(id: string, enabled: boolean) {
  return useQuery({
    queryKey: speakersKey(id),
    queryFn: () => api<Speaker[]>(`/meetings/${id}/speakers`),
    enabled,
  });
}

const NO_NAMES: SpeakerNames = {};
/** Label → name for every view that shows a speaker; renaming updates the cache, so all of them follow. */
export const useSpeakerNames = (id: string, enabled: boolean): SpeakerNames => {
  const { data } = useSpeakers(id, enabled);
  // Memoized: a fresh object every render would make everything derived from it (transcript rows) churn.
  return useMemo(() => (data ? namesOf(data) : NO_NAMES), [data]);
};

export function useSaveSpeakerName(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ label, name }: { label: string; name: string | null }) =>
      api<Speaker[]>(`/meetings/${id}/speakers`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ speakers: [{ label, name }] }),
      }),
    onSuccess: (speakers) => qc.setQueryData(speakersKey(id), speakers),
  });
}

export function useRetryMeeting(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<Meeting>(`/meetings/${id}/retry`, { method: "POST" }),
    onSuccess: (meeting) => {
      qc.setQueryData([...MEETING_KEY, id], meeting);
      void qc.invalidateQueries({ queryKey: MEETINGS_KEY });
    },
  });
}

export const searchDirectory = (q: string, signal: AbortSignal) =>
  api<DirectoryHit[]>(`/directory/search?q=${encodeURIComponent(q)}`, { signal });
