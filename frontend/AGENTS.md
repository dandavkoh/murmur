# AGENTS.md – Frontend

Gilt zusätzlich zur [Root-AGENTS.md](../AGENTS.md). Zielbild: [docs/architecture.md](../docs/architecture.md) §2.1.

## Stack

React 19 · TypeScript (strict) · Vite · Tailwind CSS v4 · vite-plugin-pwa · TanStack Query · React Router · Motion (`motion/react`) · i18next + react-i18next · Lucide · idb-keyval · openapi-typescript · Biome · Vitest + Testing Library.

Neue Dependencies nur mit Begründung. Für Datepicker, Formulare, State-Management, Icons etc. ist das Vorhandene oder die Plattform ausreichend.

## Befehle

```bash
npm install
npm run dev          # http://localhost:5173, /api → localhost:8000
VITE_HTTPS=1 npm run dev -- --host   # HTTPS im LAN, zum Testen am Handy (Mikrofon braucht HTTPS)
npm run gen:api      # src/lib/api-types.ts aus http://localhost:8000/openapi.json
npm run lint         # biome check
npm run typecheck    # tsc --noEmit
npm test             # vitest
npm run build        # dist/ (PWA)
```

## Struktur

```
src/
  main.tsx app.tsx routes.tsx
  lib/          api.ts (fetch-Wrapper), api-types.ts (GENERIERT – nicht editieren), sse.ts, format.ts, speakers.ts (@A → Name)
  components/ui Design-System (Button, Card, Sheet, StatusChip, …)
  features/     auth, meetings, recorder, upload, transcript, speakers, summary, settings
                je Feature: Komponenten + hooks (useXyz.ts) + ggf. Logik-Module mit Tests
  styles/       index.css (Tailwind-Import, @theme-Tokens, Basisstile)
```

## Regeln

- **Server-State nur über TanStack Query.** Kein globaler Store. Lokaler UI-State gehört in die Komponente. Die Aufnahme-Session liegt in einem Recorder-Context.
- **API-Typen nur aus `api-types.ts`.** Bei Backend-Änderungen `npm run gen:api` ausführen und nie Typen von Hand nachbauen.
- **Aufnahme-Daten sind heilig:**
  - Jeder Chunk geht **erst in IndexedDB**, danach ins Netz.
  - Gelöscht wird erst nach `200` vom Server.
  - Uploader-Logik ist ein reines TS-Modul (ohne React) und hat Vitest-Tests.
- **Plattformfeatures vor Libraries:** `MediaRecorder`, Web Audio, Wake Lock, Web Share, `EventSource`, `<input type="file">`, `<dialog>`, CSS-Animationen.
- **Code auf Englisch** (Bezeichner, Kommentare, Dateinamen, Tests). **UI-Texte nie im Code**, sondern über i18n (siehe unten).
- **Barrierefreiheit:**
  - echte `<button>`s
  - Labels an allen Eingaben
  - sichtbarer Fokus
  - Kontrast AA
  - `prefers-reduced-motion` respektieren
- **Mobile first:** Layout ab 360 px, Touch-Ziele ≥ 44 px, Safe-Area-Insets, einhändig bedienbar (Hauptaktionen unten).

## i18n

Alle Texte, die der Nutzer sieht, werden übersetzt. Sprachen: **Englisch (`en`, Quelle und Fallback)** und **Deutsch (`de`)**. Weitere Sprachen sollen nur eine neue JSON-Datei brauchen.

- **Bibliothek:** `i18next` + `react-i18next`. Die Spracherkennung ist selbst geschrieben und klein: gespeicherte Wahl (`localStorage`), sonst `navigator.language` (`de*` → `de`, sonst `en`). `<html lang>` folgt der aktiven Sprache.
- **Kataloge:** `src/locales/en.json` und `de.json`, Schlüssel nach Feature gruppiert (`recorder.start`, `meetings.empty.title`). Neue Texte kommen **zuerst in `en.json`**, die Typen der Schlüssel werden daraus abgeleitet, ein unbekannter Schlüssel ist ein TypeScript-Fehler.
- **Kein Text im JSX/TS:** auch `aria-label`, `title`, `placeholder`, `alt`, Toasts, Fehlermeldungen, Dokumenttitel und Zeitangaben („vor 3 Min.“) laufen über `t()`. Ausnahmen sind nur die Marke „Murmur“ und technische Bezeichner.
- **Keine Textbausteine zusammenkleben:** Platzhalter (`{{name}}`) und Plural (`_one`/`_other`) von i18next nutzen, weil Satzbau je Sprache verschieden ist.
- **Datum, Zahl, Dauer** über `Intl` mit der aktiven Sprache (zentral in `lib/format.ts`), nie von Hand formatieren.
- **Test (Pflicht):** `de.json` hat exakt dieselben Schlüssel und Platzhalter wie `en.json`; fehlende Übersetzungen lassen den Test scheitern.
- **Texte vom Backend:** API-Fehler werden **über `detail.code`** übersetzt (`errors.<code>`); die deutsche `message` ist nur der Fallback für unbekannte Codes. `meeting.error` und `status_detail` sind noch deutsche Freitexte des Backends und werden unverändert angezeigt, bis das Backend dafür Codes liefert (offener Punkt in architecture.md §14). Mails und PDF bleiben Deutsch.

## Design

Murmur soll sich hochwertig, ruhig und lebendig anfühlen: dunkle, tiefe Flächen, ein warmer „Aurora“-Verlauf als Markenzeichen und weiche Bewegungen.

**Farben** (als Tailwind-v4-`@theme`-Tokens in `styles/index.css`):

| Token | Dark (Default) | Light | Verwendung |
|---|---|---|---|
| `--color-bg` | `#0B0B14` | `#F7F6FB` | Hintergrund |
| `--color-surface` | `#151522` | `#FFFFFF` | Karten, Sheets |
| `--color-surface-2` | `#1E1E2F` | `#EFEDF7` | Eingaben, Hover |
| `--color-border` | `#2A2A3D` | `#E2DFEE` | Linien |
| `--color-text` | `#F3F2FA` | `#16151F` | Fließtext |
| `--color-muted` | `#9A98B0` | `#6B6880` | Sekundärtext |
| `--color-primary` | `#8B5CF6` | `#7C3AED` | Violett – Hauptaktion |
| `--color-accent` | `#F472B6` | `#DB2777` | Pink – Akzente |
| `--color-warm` | `#FB923C` | `#EA580C` | Orange – Aufnahme/Energie |
| `--color-success` | `#34D399` | `#059669` | fertig |
| `--color-warning` | `#FBBF24` | `#D97706` | läuft / Hinweis |
| `--color-danger` | `#F87171` | `#DC2626` | Fehler, Stopp |

- **Aurora-Verlauf:** `linear-gradient(135deg, primary → accent → warm)`. Einsatz für den Record-Button, die Wortmarke, aktive Zustände und den Fortschritt.
- **Sprecherfarben:** feste Palette aus 8 gut unterscheidbaren Tönen. Label `A`, `B` … wird deterministisch zugeordnet.

**Typografie:** „Inter Variable“ für UI, „Plus Jakarta Sans“ für Überschriften, beide via `@fontsource` lokal eingebunden. Zahlen (Timer, Dauer) mit `tabular-nums`.

**Form:**
- Radien 12 / 20 / 28 px
- weiche, farbige Schatten (`0 10px 40px -10px rgb(139 92 246 / .35)`)
- Glas-Effekt (`backdrop-blur`) sparsam für AppBar und Sheets

**Motion:**
- Seitenwechsel: Fade + 8 px Slide, 200–250 ms, `easeOut`
- Listen: gestaffelt (30 ms), Press-Feedback `scale: 0.97`
- Record-Button: pulsierende Aura (2 s Loop) und eine audio-reaktive Wellenform (Canvas, `requestAnimationFrame`, nur während der Aufnahme)
- Laufende Jobs: Shimmer im `StatusChip`, Fortschrittsring
- Fertiges Protokoll: Abschnitte blenden nacheinander ein
- Nur `transform`/`opacity` animieren. Bei `prefers-reduced-motion` gibt es keine Loops und keine Slides.

## Tests

- Vitest für Logik-Module (Uploader, Chunk-Queue, Formatierung, `@A`-Ersetzung) und kritische Komponenten.
- Kein Snapshot-Testing. End-to-End-Flows kommen in `integration02` (Playwright).
