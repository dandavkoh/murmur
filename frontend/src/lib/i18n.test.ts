import de from "../locales/de.json";
import en from "../locales/en.json";

function flatten(obj: object, prefix = "", out: Record<string, string> = {}) {
  for (const [k, v] of Object.entries(obj)) {
    const key = prefix ? `${prefix}.${k}` : k;
    if (typeof v === "string") out[key] = v;
    else flatten(v, key, out);
  }
  return out;
}
const placeholders = (s: string) => (s.match(/{{\s*\w+\s*}}/g) ?? []).sort();

describe("locale catalogs", () => {
  const enFlat = flatten(en);
  const deFlat = flatten(de);

  it("de has exactly the keys of en", () => {
    expect(Object.keys(deFlat).sort()).toEqual(Object.keys(enFlat).sort());
  });

  it("de uses the same placeholders as en", () => {
    for (const [key, value] of Object.entries(enFlat)) {
      expect(placeholders(deFlat[key] ?? ""), key).toEqual(placeholders(value));
    }
  });
});
