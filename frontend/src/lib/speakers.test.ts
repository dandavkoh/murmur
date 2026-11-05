import { beforeAll, describe, expect, it } from "vitest";
import i18n from "./i18n";
import { namesOf, replaceSpeakerRefs, speakerName } from "./speakers";

beforeAll(() => i18n.changeLanguage("en"));

const names = namesOf([
  { label: "A", name: "Steve" },
  { label: "B", name: null },
]);

describe("speakers", () => {
  it("uses the name, else a neutral fallback", () => {
    expect(speakerName("A", names)).toBe("Steve");
    expect(speakerName("B", names)).toBe("Speaker B");
    expect(speakerName("B", { B: "  " })).toBe("Speaker B");
  });

  it("replaces @A references but only for known labels", () => {
    expect(replaceSpeakerRefs("@A asks @B; @Z stays", names)).toBe(
      "Steve asks Speaker B; @Z stays",
    );
  });

  it("leaves e-mail addresses alone", () => {
    expect(replaceSpeakerRefs("mail a@A.com or (@A)", names)).toBe("mail a@A.com or (Steve)");
  });
});
