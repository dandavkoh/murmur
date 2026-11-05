import { describe, expect, it } from "vitest";
import { parseRef, protocolText, type SummaryContent } from "./summary";

const labels = {
  summary: "Summary",
  topics: "Topics",
  decisions: "Decisions",
  tasks: "Tasks",
  openPoints: "Open points",
  nextSteps: "Next steps",
  owner: "Owner",
  due: "Due",
  none: (s: string) => `No ${s} recognised`,
};

describe("parseRef", () => {
  it("reads the segment idx", () => {
    expect(parseRef("S0042")).toBe(42);
    expect(parseRef("S0000")).toBe(0);
  });
  it("rejects anything else", () => {
    expect(parseRef("42")).toBeNull();
    expect(parseRef("X0042")).toBeNull();
  });
});

describe("protocolText", () => {
  const content: SummaryContent = {
    title: "",
    summary: "@A opens.",
    topics: [],
    decisions: [{ text: "Ship it", refs: ["S0001"] }],
    tasks: [{ text: "Offer", owner: "@A", due: "Friday", refs: ["S0001"] }],
    open_points: [],
    next_steps: [],
  };
  const text = protocolText("Weekly", content, { A: "Katie" }, labels);

  it("replaces speaker placeholders", () => {
    expect(text).toContain("Katie opens.");
    expect(text).toContain("- Offer · Owner: Katie · Due: Friday");
  });
  it("states empty sections instead of hiding them", () => {
    expect(text).toContain("No topics recognised");
  });
});
