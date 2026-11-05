import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import type { components } from "../../lib/api-types";
import { replaceSpeakerRefs, type SpeakerNames } from "../../lib/speakers";
import { MEETING_KEY, MEETINGS_KEY, type Meeting } from "../meetings/meetings";

export type SummaryContent = components["schemas"]["SummaryContent"];
type SummaryOut = components["schemas"]["SummaryOut"];

export const summaryKey = (id: string) => ["summary", id] as const;

export function useSummary(id: string, enabled: boolean) {
  return useQuery({
    queryKey: summaryKey(id),
    queryFn: () => api<SummaryOut>(`/meetings/${id}/summary`),
    enabled,
  });
}

export function useRegenerate(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<Meeting>(`/meetings/${id}/summary/regenerate`, { method: "POST" }),
    onSuccess: (meeting) => {
      // Status becomes `summarizing`: the detail page reopens its SSE stream and shows the timeline.
      qc.setQueryData([...MEETING_KEY, id], meeting);
      void qc.invalidateQueries({ queryKey: MEETINGS_KEY });
    },
  });
}

export const useSendMail = (id: string) =>
  useMutation({ mutationFn: () => api<void>(`/meetings/${id}/email`, { method: "POST" }) });

/** `S0042` → segment idx 42; anything else is not a transcript reference. */
export function parseRef(ref: string): number | null {
  const m = /^S(\d+)$/.exec(ref);
  return m?.[1] ? Number(m[1]) : null;
}

export type Section = "summary" | "topics" | "decisions" | "tasks" | "openPoints" | "nextSteps";

export type CopyLabels = Record<Section, string> & {
  owner: string;
  due: string;
  none: (section: Section) => string;
};

/** Plain-text version for the clipboard; speaker placeholders become names, empty sections stay honest. */
export function protocolText(
  title: string,
  c: SummaryContent,
  names: SpeakerNames,
  l: CopyLabels,
): string {
  const n = (s: string) => replaceSpeakerRefs(s, names);
  const list = (section: Section, lines: string[]) =>
    `${l[section]}\n${lines.length ? lines.map((x) => `- ${x}`).join("\n") : l.none(section)}`;
  const task = (x: SummaryContent["tasks"][number]) =>
    [n(x.text), x.owner ? `${l.owner}: ${n(x.owner)}` : "", x.due ? `${l.due}: ${x.due}` : ""]
      .filter(Boolean)
      .join(" · ");
  return [
    title,
    `${l.summary}\n${n(c.summary).trim() || l.none("summary")}`,
    list(
      "topics",
      c.topics.map((x) => `${n(x.title)}${x.summary ? `: ${n(x.summary)}` : ""}`),
    ),
    list(
      "decisions",
      c.decisions.map((x) => n(x.text)),
    ),
    list("tasks", c.tasks.map(task)),
    list(
      "openPoints",
      c.open_points.map((x) => n(x.text)),
    ),
    list(
      "nextSteps",
      c.next_steps.map((x) => n(x.text)),
    ),
  ].join("\n\n");
}
