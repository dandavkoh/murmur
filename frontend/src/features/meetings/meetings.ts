import {
  type InfiniteData,
  keepPreviousData,
  type Query,
  queryOptions,
  useInfiniteQuery,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";
import { api } from "../../lib/api";
import type { components } from "../../lib/api-types";

export type Meeting = components["schemas"]["MeetingOut"];
type MeetingPage = components["schemas"]["MeetingPage"];
type MeetingStatus = Meeting["status"];

export const PAGE_SIZE = 30;
export const POLL_MS = 5_000;
export const MEETINGS_KEY = ["meetings"] as const;
/** Detail of one meeting: `[...MEETING_KEY, id]`. Not a prefix of MEETINGS_KEY, so list refetches skip it. */
export const MEETING_KEY = ["meeting"] as const;

export const meetingQuery = (id: string) =>
  queryOptions({ queryKey: [...MEETING_KEY, id], queryFn: () => api<Meeting>(`/meetings/${id}`) });

/** Statuses where the backend is still working; only these keep the list polling. */
const PROCESSING: ReadonlySet<MeetingStatus> = new Set([
  "uploading",
  "queued",
  "transcribing",
  "summarizing",
]);

export const isProcessing = (m: Pick<Meeting, "status">): boolean => PROCESSING.has(m.status);

export type AgeGroup = "today" | "week" | "older";

const DAY_MS = 86_400_000;

/** Splits a newest-first list into today / last 7 days / older (local time), keeping the order. */
export function groupByAge(
  items: readonly Meeting[],
  now: Date = new Date(),
): { group: AgeGroup; items: Meeting[] }[] {
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const buckets: Record<AgeGroup, Meeting[]> = { today: [], week: [], older: [] };
  for (const m of items) {
    const created = new Date(m.created_at).getTime();
    const group: AgeGroup =
      created >= startOfToday ? "today" : created >= startOfToday - 6 * DAY_MS ? "week" : "older";
    buckets[group].push(m);
  }
  return (["today", "week", "older"] as const)
    .filter((group) => buckets[group].length > 0)
    .map((group) => ({ group, items: buckets[group] }));
}

/** Poll only while a loaded meeting is being processed; an idle list makes no background requests. */
export function pollInterval(
  query: Query<MeetingPage, Error, InfiniteData<MeetingPage, string | null>>,
) {
  const pages = query.state.data?.pages;
  return pages?.some((p) => p.items.some(isProcessing)) ? POLL_MS : false;
}

export function useMeetings(search: string) {
  return useInfiniteQuery({
    queryKey: [...MEETINGS_KEY, search],
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) => {
      const params = new URLSearchParams({ limit: String(PAGE_SIZE) });
      if (search) params.set("q", search);
      if (pageParam) params.set("cursor", pageParam);
      return api<MeetingPage>(`/meetings?${params}`);
    },
    getNextPageParam: (last) => last.next_cursor,
    // Keep the old list on screen while a new search term loads (no skeleton flash).
    placeholderData: keepPreviousData,
    refetchInterval: pollInterval,
  });
}

export function useRenameMeeting() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) =>
      api<Meeting>(`/meetings/${id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title }),
      }),
    onSuccess: (meeting) => {
      qc.setQueryData([...MEETING_KEY, meeting.id], meeting); // an open detail page updates at once
      // Not returned: the dialog should not wait for the list refetch.
      void qc.invalidateQueries({ queryKey: MEETINGS_KEY });
    },
  });
}

export function useDeleteMeeting() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api<void>(`/meetings/${id}`, { method: "DELETE" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: MEETINGS_KEY }),
  });
}
