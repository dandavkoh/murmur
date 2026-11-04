import { formatDuration, formatRelative } from "./format";
import "./i18n";

describe("format", () => {
  it("formats durations", () => {
    expect(formatDuration(65)).toBe("1:05");
    expect(formatDuration(3725)).toBe("1:02:05");
    expect(formatDuration(-3)).toBe("0:00");
  });

  it("formats relative time via Intl", () => {
    expect(formatRelative(0, 3 * 60_000)).toMatch(/3 minutes ago/);
  });
});
