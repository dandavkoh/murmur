import { describe, expect, it } from "vitest";
import type { Segment } from "./meeting-detail";
import { activeSegment } from "./transcript-tab";

const seg = (idx: number, start_s: number): Segment => ({
  idx,
  start_s,
  end_s: start_s + 5,
  speaker: "A",
  text: "x",
});
const segments = [seg(0, 0), seg(1, 5), seg(2, 12)];

describe("activeSegment", () => {
  it("picks the last segment that has started", () => {
    expect(activeSegment(segments, 0)).toBe(0);
    expect(activeSegment(segments, 4.9)).toBe(0);
    expect(activeSegment(segments, 5)).toBe(1);
    expect(activeSegment(segments, 999)).toBe(2);
  });

  it("returns -1 before the first segment and for an empty list", () => {
    expect(activeSegment([seg(0, 3)], 1)).toBe(-1);
    expect(activeSegment([], 1)).toBe(-1);
  });
});
