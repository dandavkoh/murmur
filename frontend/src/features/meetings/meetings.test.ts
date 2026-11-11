import { describe, expect, it } from "vitest";
import { groupByAge, isProcessing, type Meeting, pollInterval } from "./meetings";

const NOW = new Date(2026, 10, 5, 12, 0); // Thu 5 Nov 2026, local noon

const meeting = (id: string, created: Date, status: Meeting["status"] = "done"): Meeting => ({
  id,
  title: id,
  source: "upload",
  status,
  status_detail: null,
  progress: 0,
  error: null,
  duration_s: 60,
  language: null,
  created_at: created.toISOString(),
  finished_at: null,
  audio_deleted_at: null,
  role: "owner",
});

describe("groupByAge", () => {
  it("splits into today, last week and older and keeps the order", () => {
    const items = [
      meeting("a", new Date(2026, 10, 5, 8)),
      meeting("b", new Date(2026, 10, 3)),
      meeting("c", new Date(2026, 10, 1)),
      meeting("d", new Date(2026, 9, 20)),
    ];
    const groups = groupByAge(items, NOW);
    expect(groups.map((g) => [g.group, g.items.map((m) => m.id)])).toEqual([
      ["today", ["a"]],
      ["week", ["b", "c"]],
      ["older", ["d"]],
    ]);
  });

  it("omits empty groups", () => {
    expect(groupByAge([meeting("a", new Date(2026, 0, 1))], NOW).map((g) => g.group)).toEqual([
      "older",
    ]);
  });
});

describe("polling", () => {
  it("treats only server-side work as processing", () => {
    expect(isProcessing({ status: "transcribing" })).toBe(true);
    expect(isProcessing({ status: "done" })).toBe(false);
    expect(isProcessing({ status: "failed" })).toBe(false);
    expect(isProcessing({ status: "recording" })).toBe(false);
  });

  it("polls while a meeting is processing and stops otherwise", () => {
    const query = (status: Meeting["status"]) =>
      ({
        state: {
          data: { pages: [{ items: [meeting("a", NOW, status)], next_cursor: null }] },
        },
      }) as unknown as Parameters<typeof pollInterval>[0];
    expect(pollInterval(query("summarizing"))).toBeGreaterThan(0);
    expect(pollInterval(query("done"))).toBe(false);
  });
});
