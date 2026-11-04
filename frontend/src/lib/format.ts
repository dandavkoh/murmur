import i18n from "./i18n";

const lang = () => i18n.language;

export const formatDate = (date: Date | string | number): string =>
  new Intl.DateTimeFormat(lang(), { dateStyle: "medium", timeStyle: "short" }).format(
    new Date(date),
  );

export const formatNumber = (n: number): string => new Intl.NumberFormat(lang()).format(n);

/** 3725 → "1:02:05", 65 → "1:05" (language-independent clock format). */
export function formatDuration(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const h = Math.floor(s / 3600);
  const mm = Math.floor((s % 3600) / 60);
  const ss = String(s % 60).padStart(2, "0");
  return h > 0 ? `${h}:${String(mm).padStart(2, "0")}:${ss}` : `${mm}:${ss}`;
}

/** Relative time ("3 minutes ago") via Intl. */
export function formatRelative(date: Date | string | number, now = Date.now()): string {
  const diffS = Math.round((new Date(date).getTime() - now) / 1000);
  const rtf = new Intl.RelativeTimeFormat(lang(), { numeric: "auto" });
  const units: [Intl.RelativeTimeFormatUnit, number][] = [
    ["day", 86400],
    ["hour", 3600],
    ["minute", 60],
  ];
  for (const [unit, secs] of units) {
    if (Math.abs(diffS) >= secs) return rtf.format(Math.round(diffS / secs), unit);
  }
  return rtf.format(diffS, "second");
}
