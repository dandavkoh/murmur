import { normalizeUsername } from "./auth";

describe("normalizeUsername", () => {
  it.each([
    ["alice", "alice"],
    ["  alice  ", "alice"],
    ["MANNER\\alice", "alice"],
    ["manner\\ alice ", "alice"],
    ["MANNER\\\\alice", "alice"],
  ])("turns %j into %j", (input, expected) => {
    expect(normalizeUsername(input)).toBe(expected);
  });
});
