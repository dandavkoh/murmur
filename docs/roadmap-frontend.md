# Roadmap Frontend

Start erst, wenn **backend10** ✅ ist. Das Frontend arbeitet in der Entwicklung gegen das echte Backend (`AUTH_MODE=dev`), es gibt also keine Mocks.
Pro Session **genau eine Phase**. Nach Abschluss die Checkboxen abhaken, `Status` auf ✅ setzen und Abweichungen unter „Notizen“ festhalten.

Status-Legende: ⬜ offen · 🟨 in Arbeit · ✅ fertig

**Querschnitt i18n (gilt für jede Phase):** Alle sichtbaren Texte laufen von Anfang an über i18n, erst Englisch und Deutsch (siehe [frontend/AGENTS.md](../frontend/AGENTS.md#i18n)). Die Beispiel-Texte in den Phasen unten sind deutsch formuliert, im Code stehen aber nur Schlüssel in `en.json` und `de.json`. Jede Phase pflegt beide Kataloge mit.

---

## frontend01 – Projekt-Skeleton & PWA-Basis

**Status:** ✅
**Ziel:** Lauffähige, installierbare PWA-Hülle mit API-Anbindung.

- [x] Vite + React 19 + TypeScript (strict) in `frontend/`. Tailwind CSS v4 (`@tailwindcss/vite`), Biome (lint+format), Vitest + Testing Library.
- [x] `vite-plugin-pwa`:
  - Manifest (Name „Murmur“, `display: standalone`, Theme-Farbe)
  - Icons (maskable), App-Shell-Precaching
  - `/api` ist **nie** gecacht
- [x] Vite-Proxy `/api` → `http://localhost:8000` (SSE-tauglich), optional HTTPS per `@vitejs/plugin-basic-ssl` bei `VITE_HTTPS=1` (für Tests am Handy)
- [x] `npm run gen:api`: `openapi-typescript` → `src/lib/api-types.ts`; dünner `fetch`-Wrapper `src/lib/api.ts` (Cookies, Fehler → typisierte Exceptions, 401 → Login)
- [x] TanStack Query Provider, React Router (Routen: `/login`, `/`, `/record`, `/upload`, `/m/:id`, `/settings`)
- [x] Fonts lokal via `@fontsource` (offline-fähig)
- [x] i18n-Grundlage:
  - `i18next` + `react-i18next`, `src/lib/i18n.ts` mit Spracherkennung (Speicher → `navigator.language` → `en`) und `<html lang>`
  - Kataloge `src/locales/en.json` + `de.json`, typisierte Schlüssel aus `en.json`
  - Vitest: `de.json` und `en.json` haben dieselben Schlüssel und Platzhalter
  - `lib/format.ts` für Datum/Zahl/Dauer über `Intl`
  - API-Fehler werden über `detail.code` → `errors.<code>` übersetzt, Fallback ist `message`
- [x] `.vscode` ergänzen: Biome, Tailwind IntelliSense, Launch „Frontend: Chrome“, Compound „Full Stack“
- [x] `compose.dev.yaml` um Service `frontend` (Vite mit HMR) erweitern

**Akzeptanz:** `npm run dev` zeigt die App-Hülle; `npm run build` erzeugt eine PWA (Lighthouse „installable“); `npm run lint` und `npm test` sind grün.

**Notizen:**
- Versionen: Vite 8, React 19, Tailwind 4, Biome 2, Vitest 5. **TypeScript ist auf 5.x gepinnt**: `openapi-typescript` braucht die JS-API von TS 5 und stürzt mit TS 7 (native Compiler) ab. Aufheben, sobald `openapi-typescript` TS 7 unterstützt.
- `npm audit` meldet 12 Funde (moderate/low) in Build-Tools (`workbox-build`, `openapi-typescript` → `glob`/`minimatch`/`deepmerge`). Nur Dev-/Build-Zeit, nichts davon landet im Bundle.
- Service-Worker: Precache nur für die App-Hülle (`js, css, html, svg, png, woff2`), kein Runtime-Caching, `/api/*` ist von der Navigations-Fallback-Route ausgenommen. Es gibt keinen Offline-Modus für Daten.
- Neu: `VITE_API_TARGET` (Proxy-Ziel, Default `:8000`), nötig im Docker-Dev und wenn `:8000` belegt ist (architecture.md §12). `gen:api` nutzt fest `:8000`; bei anderem Port `npx openapi-typescript http://localhost:<port>/openapi.json -o src/lib/api-types.ts`.
- Dockerfile hat jetzt eine Node-Stage (Frontend-Build → `app/static`); `compose.dev.yaml` hat den Service `frontend` (Vite + HMR). Beides ungetestet, da Docker-Build hier nicht gelaufen ist.
- Icons sind generierte Platzhalter (Aurora-Wellenform), Austausch gegen ein richtiges Logo möglich.
- Nur die Tokens, die die Hülle braucht, sind in `styles/index.css`; das vollständige Design-System (Light-Theme, Radien, Schatten) folgt in frontend02.
- Lighthouse „installable“ nicht gemessen; Manifest, Icons (inkl. maskable) und Service-Worker werden vom Build erzeugt.
- Routen sind Stubs; `/login`-Redirect bei 401 ist verdrahtet (`setUnauthorizedHandler`).


---

## frontend02 – Design-System & Motion

**Status:** ✅
**Ziel:** Ein eigenständiger, hochwertiger Look als Basis aller Screens.

- [x] Design-Tokens in `src/styles/index.css` (`@theme`) gemäß [frontend/AGENTS.md](../frontend/AGENTS.md#design): Farben (Aurora-Verlauf), Radien, Schatten, Typo-Skala. Dark (Default) + Light über `prefers-color-scheme`.
- [x] UI-Komponenten in `src/components/ui/`: `Button` (primary/ghost/danger, Loading), `Card`, `Badge`/`StatusChip`, `Input`, `Sheet` (Bottom-Sheet), `Dialog`, `Toast`, `Skeleton`, `EmptyState`, `ProgressRing`, `AppBar`, `BottomNav`
- [x] Motion-Grundlagen: Seitenübergänge, gestaffelte Listen, Press-Feedback (scale 0.97), `prefers-reduced-motion` respektiert
- [x] Hintergrund: dezente animierte Aurora-Gradient-Fläche (CSS, GPU-freundlich)
- [x] Safe-Area-Insets (iPhone Notch/Home-Indicator), Touch-Ziele ≥ 44 px
- [x] Interne Demo-Route `/_ui` (nur in Dev) mit allen Komponenten

**Akzeptanz:** `/_ui` sieht auf 375 px und Desktop stimmig aus, in Dark und Light; keine Layout-Sprünge; a11y-Basics (Fokus-Ringe, Labels, Kontrast AA).

**Notizen:**
- Neue Dependencies: `motion` (laut Stack vorgesehen) und `lucide-react` (Icons, laut Stack). Beide sind tree-shaken, das Haupt-Bundle liegt bei ca. 172 KB gzip.
- Tokens stehen in `@theme static` (sonst entfernt Tailwind ungenutzte Variablen, z. B. die Sprecherfarben). Light-Werte kommen per `prefers-color-scheme` auf `:root`. Dazu kamen `--color-on-primary` (Text auf Aurora/Primär: Dunkel in Dark, Weiß in Light, weil Weiß auf der Dark-Palette AA verfehlt) und `--color-speaker-1…8`. Die Light-Sprecherfarben 3, 4, 5, 8 sind dunkler als die Statusfarben, damit weiße Initialen AA halten.
- Der primäre Button nutzt den Verlauf nur von Primary nach Accent: Weiß auf dem Orange-Ende des Aurora-Verlaufs verfehlt in Light AA. Der volle Aurora-Verlauf (3 Stopps) bleibt für Record-Button, Wortmarke, Fortschritt und Rahmen (nur Icons/große Flächen).
- `StatusChip` nimmt direkt den Backend-`MeetingStatus`, Text bleibt in Textfarbe (AA), der Ton zeigt sich in Punkt, Füllung und Ring. `Badge` ist die generische Variante.
- `Sheet` und `Dialog` basieren auf nativem `<dialog>` (Fokusfalle, Esc, inerter Hintergrund) und AnimatePresence; das Sheet lässt sich am Griff nach unten wegziehen.
- Zusätzlich zur Liste: `RecordButton` (Aura nur während der Aufnahme, die audio-reaktive Wellenform folgt mit der Aufnahme-Phase), `WaveMark`/`Wordmark`, `AuroraBackground`, `Reveal`/`PageTransition`, `SpeakerBadge` + `lib/speaker-colors.ts`, `ToastProvider`/`useToast`. `BottomNav` ist ein schwebendes Glas-Dock mit erhöhtem Record-Button; `Shell` nutzt jetzt AppBar, BottomNav und Aurora-Hintergrund.
- Reduced Motion: `MotionConfig reducedMotion="user"` (keine Slides/Scales, Fades bleiben) plus CSS-Regel, die Loops beendet; Aura-Ringe sind dann ausgeblendet. Nicht im Browser-Emulator geprüft (keine Emulation verfügbar), nur per Code.
- `/_ui` ist nur in Dev vorhanden (`import.meta.env.DEV`, im Prod-Bundle nicht enthalten, geprüft). Geprüft per Screenshot: 375 px und Desktop, Dark und Light (Light-Desktop nur oben). Kontrast per Rechnung geprüft, nicht mit einem Tool gemessen.
- Biome meldet 5 Warnungen (`!important` im Reduced-Motion-Block); hier gewollt, da die Regel alle Animationen überstimmen soll.
- Der ProgressRing animiert `stroke-dashoffset` (nicht nur transform/opacity), bewusst für einen kleinen SVG-Ring (Kommentar im Code).
- `.claude/launch.json` (Preview-Konfiguration) wurde angelegt, aber nicht committet.

---

## frontend03 – Login & Session

**Status:** ✅
**Ziel:** Anmeldung mit dem Windows-Konto.

- [x] Login-Screen: Logo/Wortmarke animiert, Felder „Benutzername“ (ohne Domäne, `MANNER\` wird toleriert und abgeschnitten) + „Passwort“, Fehlerzustände (falsch, gesperrt, Server nicht erreichbar)
- [x] `useMe()`-Query, Route-Guard, Logout im Settings-Screen
- [x] Autofill-freundlich (`autocomplete="username"`/`"current-password"`)

**Akzeptanz:** Login/Logout per Dev-User; Reload bleibt eingeloggt; abgelaufene Session führt sauber zum Login.

**Notizen:**
- Neu: `features/auth/` (`auth.ts` mit `useMe`/`useLogin`/`useLogout` und `normalizeUsername`, `login-page.tsx`, `require-auth.tsx`) und `features/settings/settings-page.tsx` (Konto + Abmelden). Der `QueryClient` liegt jetzt in `lib/query-client.ts`, damit der 401-Handler in `routes.tsx` den Cache leeren kann.
- Login-Screen nur aus frontend02-Bausteinen: `AuroraBackground`, animierte `WaveMark`, Wortmarke (Fade + 12 px Slide), `Card` (aurora), `Input`, `Button` mit Loading, `Reveal`. Bei Fehlern wird das Passwort geleert und fokussiert; Serverseitiges (gesperrt, Anmeldedienst, Netz) hat Warn-, Falscheingaben Fehlerton.
- `normalizeUsername` schneidet alles bis zum letzten `\` ab (also auch `manner\`); UPN-Form (`user@domain`) wird nicht umgeschrieben, das Backend entscheidet.
- Guard `RequireAuth` umschließt die Shell: 401 → `/login`; andere Fehler (Server weg) zeigen einen Hinweis mit „Erneut versuchen“ statt Login.
- Abgelaufene Session: Jeder 401 außerhalb von `/auth/login` leert den Cache und führt zu `/login`. Der Hinweis „Sitzung abgelaufen“ erscheint nur, wenn vorher jemand angemeldet war, nicht bei einem normalen Erstbesuch.
- Gefunden beim Browsertest: Bei totem Backend antwortet der Proxy mit einem 5xx ohne `detail.code`. `api.ts` macht daraus jetzt einen `NetworkError` („Server nicht erreichbar“), sonst erschien „Etwas ist schiefgelaufen“. 5xx mit Code (z. B. `directory_unavailable`) bleibt unverändert.
- Neue Fehlertexte `errors.too_many_attempts` und `errors.directory_unavailable`, `network` und `invalid_credentials` freundlicher formuliert (en + de).
- Im Browser geprüft (Dev-User alice, `AUTH_MODE=dev`): Redirect `/` → `/login`, falsches Passwort, Login mit `MANNER\alice`, Reload auf `/settings` bleibt angemeldet, Logout, abgelaufene Session (Cookie serverseitig entfernt, dann API-Aufruf), Server aus. Sperre (429) per Backend-Aufruf und Komponententest, nicht per Klick in der UI.
- Port 8000 war lokal belegt (fremder Prozess); Backend lief auf 8001, Frontend mit `VITE_API_TARGET=http://localhost:8001`. `.claude/launch.json` (nicht committet) hat dafür jetzt den Eintrag `backend-dev-auth`.
- Kein `@testing-library/user-event` installiert; die Komponententests nutzen `fireEvent` statt einer neuen Dependency.
- Offen für später: Eine abgelaufene Session wird erst beim nächsten API-Aufruf bemerkt (heute nur `/auth/me`, `staleTime` 5 min); ab frontend04 laufen ohnehin laufend Queries.

---

## frontend04 – Meeting-Übersicht

**Status:** ✅
**Ziel:** Startseite mit allen eigenen Meetings, laufenden und vergangenen.

- [x] Liste gruppiert („Heute“, „Diese Woche“, „Älter“), Karte mit Titel, Datum, Dauer, `StatusChip` (mit Shimmer bei laufenden Jobs), Fortschritt
- [x] Suche (Titel), Infinite Scroll (Cursor)
- [x] Polling nur solange etwas läuft (`refetchInterval` bedingt)
- [x] Großer, animierter Aufnahme-FAB + sekundäre Aktion „Datei hochladen“
- [x] Empty State mit Illustration/Animation, Skeletons beim Laden
- [x] Swipe/Long-Press-Menü: Umbenennen, Löschen (mit Bestätigung)

**Akzeptanz:** Liste aktualisiert sich selbst, wenn ein Meeting im Hintergrund fertig wird; flüssig bei 200+ Meetings.

**Notizen:**
- Neu: `features/meetings/` (`meetings.ts` mit `useMeetings`/Rename/Delete, `groupByAge`, `pollInterval`; `meeting-card.tsx`; `meetings-page.tsx`) und `scripts/seed-meetings.sh` (legt per API N leere Testmeetings an, `MURMUR_URL=http://localhost:8001 scripts/seed-meetings.sh 220`). Route `/` zeigt jetzt die Übersicht.
- Polling: `refetchInterval` liefert 5 s, solange ein geladenes Meeting `uploading`, `queued`, `transcribing` oder `summarizing` ist, sonst `false`. `recording` zählt nicht dazu, sonst würde eine vergessene Aufnahme ewig pollen. TanStack Query pollt zudem nicht im Hintergrund-Tab. Im Browser geprüft: Meeting per DB auf „transcribing“ und dann „done“ gesetzt, die Liste folgt ohne Reload; im Leerlauf 0 Requests an `/api/meetings` in 12 s.
- Performance: Seiten à 30 per Cursor, IntersectionObserver-Sentinel (600 px Vorlauf). Off-Screen-Karten überspringen Layout und Paint per `content-visibility: auto` (Plattform statt Virtualisierungs-Library). Mit 224 Meetings ca. 3.400 DOM-Knoten, flüssig. Der Fortschrittsbalken animiert nur `transform`. Das Einblenden staffelt nur die ersten 10 Karten.
- Abweichung FAB: Der erhöhte Aufnahme-Button im Bottom-Dock ist der Aufnahme-FAB (immer in Daumenreichweite, ein zweiter würde ihn doppeln). Im Empty State gibt es zusätzlich den großen `RecordButton`. „Datei hochladen“ ist ein Button im Seitenkopf.
- Abweichung Menü: Statt Swipe/Long-Press gibt es einen „⋯“-Button (44 px) pro Karte; er öffnet ein Sheet mit Umbenennen (Sheet mit Eingabe) und Löschen (Dialog mit Bestätigung). Swipe kollidiert mit Scrollen und ist nicht per Tastatur erreichbar; ein `contextmenu`-Handler würde das Browser-Rechtsklick-Menü (Link in neuem Tab) kapern und feuert unter iOS nicht.
- Code-Review (react-reviewer, security-reviewer) eingearbeitet: Fehler von Umbenennen/Löschen erscheinen im Dialog (ein Toast läge unter dem modalen `<dialog>`); nach einem fehlgeschlagenen Nachladen kein automatischer Retry-Loop, stattdessen Button „Mehr laden“; der Fehler-State ersetzt die Liste nur, wenn es keine Daten gibt (sonst würde ein einzelner fehlgeschlagener Poll sie überdecken); `keepPreviousData` gegen Skeleton-Flackern bei der Suche; `<li>` mit Padding, weil `content-visibility` Schatten und Hover-Lift abschneidet; Mutationen warten nicht auf den Refetch; Suchfeld `maxLength` 100; Seed-Skript liest das Passwort aus `MURMUR_PASSWORD` statt aus einem Argument.
- Modal-Fokus (`components/ui/modal.tsx`) nachgezogen: Wird ein Modal aus einem anderen geöffnet (Menü → Umbenennen), kehrt der Fokus beim Schließen zum ursprünglichen Auslöser außerhalb jedes Dialogs zurück (nicht zum Button des verschwindenden Menüs; ein entfernter Auslöser wie nach „Löschen“ wird übersprungen). `autoFocus` greift nicht, weil `showModal()` erst nach dem Commit läuft; stattdessen fokussiert das Modal nach dem Öffnen das erste Element mit `data-autofocus`. Zwei Vitest-Tests (`modal.test.tsx`, `showModal` in jsdom per Polyfill); im echten Browser nicht erneut geprüft.
- Offen aus dem Review (nicht umgesetzt): (1) Polling lädt alle geladenen Seiten neu (bei N Seiten N Requests pro 5 s), bewusst akzeptiert, solange ein Meeting läuft. (2) Beim Wechsel Menü → Umbenennen überlagern sich kurz zwei Backdrops.
- Suche ist lokaler State mit 300 ms Debounce (kein URL-Parameter). Die Suche läuft serverseitig (`q`), der Cache ist pro Suchbegriff.
- `ApiError.userMessage` gibt jetzt `String(...)` zurück: Mit verschachtelten Locale-Gruppen (`meetings.groups.*`) wird der Rückgabetyp von `t(key)` zu einer Union mit Objekten.
- Im Browser bei 375 px geprüft (Dev-User alice, Backend auf 8001): Liste, Skeleton, Infinite Scroll, Umbenennen, Löschen, Suche ohne Treffer, Empty State (bob). Dark/Light und Desktop nicht erneut geprüft. Reduced Motion nur per Code.
- Beobachtung: Ein per API angelegtes Meeting ohne Audio steht auf `uploading`, nicht `recording`. Der Seed-Status wurde für die Tests direkt in der SQLite-DB umgesetzt.
- Biome meldet weiterhin nur die 5 bekannten `!important`-Warnungen.

---

## frontend05 – Aufnahme (Recorder)

**Status:** ✅
**Ziel:** Verlustfreie Aufnahme über Stunden, das Herzstück der App.

- [x] `features/recorder/`:
  - `MediaRecorder` mit MIME-Auswahl (`audio/webm;codecs=opus` → `audio/mp4` Fallback), `timeslice` 3 s, `echoCancellation`/`noiseSuppression` aus (bessere Diarisierung) – im Spike prüfen
- [x] **Chunk-Queue in IndexedDB** (`idb-keyval`): `(meetingId, part, seq) → Blob`.
  - Uploader mit Retry/Backoff, Online/Offline-Erkennung, 409-Handling (`next_seq`).
  - Löschen erst nach Server-Bestätigung.
- [x] Wake Lock (bei `visibilitychange` neu anfordern), `beforeunload`-Warnung, `navigator.storage.persist()`
- [x] **Wiederaufnahme:** Beim App-Start offene Aufnahmen in IndexedDB finden → Rest hochladen → Dialog „Aufnahme fortsetzen (neuer Abschnitt)“ oder „Beenden & verarbeiten“
- [x] UI:
  - riesiger Record-Button mit pulsierender Aura
  - audio-reaktive Wellenform/Blob (Web Audio `AnalyserNode` + Canvas)
  - Timer, Pause/Fortsetzen
  - Upload-Status („alles gesichert“ / „3 Abschnitte ausstehend“)
  - Titel optional während der Aufnahme
- [x] Live-Transkript-Ticker per SSE (ein-/ausklappbar), Hinweis bei `degraded`
- [x] iOS-Hinweis: „Display anlassen – iOS pausiert Aufnahmen im Hintergrund“
- [x] Stopp → `finish` → Navigation zum Meeting-Detail
- [x] Vitest: Uploader-Logik (Reihenfolge, Retry, 409, Offline) mit Fake-`fetch`

**Akzeptanz:**
- 10-Minuten-Aufnahme mit zwischenzeitlich deaktiviertem WLAN kommt vollständig an (serverseitige Dauer ≈ Aufnahmedauer).
- Ein Reload mitten in der Aufnahme verliert maximal den laufenden 3-s-Chunk.

**Notizen:**
- Neu: `features/recorder/` mit `chunk-store.ts` (IndexedDB), `uploader.ts` (reines TS, kein React), `recorder-controller.ts` (MediaRecorder, Session, Finish), `media.ts` (MIME, Mikrofon, Wake Lock), `record-page.tsx`, `waveform.tsx`, `live-transcript.tsx`, `resume-dialog.tsx`, `recorder-guard.tsx` (im Shell: init, `beforeunload`, Dialog), dazu `lib/sse.ts`. `RecordButton` hat eine neue Größe `xl`. Neue Dependency: `idb-keyval` (steht schon im Stack).
- Chunks liegen unter `["chunk", meetingId, part, seq]` als `ArrayBuffer` (nicht als Blob: Safari verliert Blobs in IndexedDB), die Session unter `["session", meetingId]` (`title`, `mime`, `part`, `chunks`, `elapsedMs`, `phase`). Der Session-Eintrag wird vor dem ersten aufgenommenen Byte geschrieben.
- Uploader: strikt ein Request zur Zeit in (part, seq)-Reihenfolge, Löschen erst nach `200`. Retry mit Backoff 1 s → 30 s (ohne Jitter) bei Netzfehler, 5xx, 408, 429. Offline wartet er auf das `online`-Event, probiert aber nach 10 s trotzdem, weil `navigator.onLine` lügen kann. `409 chunk_out_of_order`: Chunks unterhalb `next_seq` hat der Server schon und werden gelöscht. Fehlt dem Server etwas, das lokal nicht mehr da ist (Lücke), oder kommt ein anderer 409-Code, hält die Queue an (`stalled`), **nichts wird gelöscht**. `401` und übrige 4xx halten ebenfalls an, mit den Daten im Speicher; `finalize()` startet neu. 15 Vitest-Tests.
- Abweichung: Der Aufnahme-Zustand liegt in einem Modul-Singleton (`recorderController`) mit `useSyncExternalStore` statt in einem React-Context. Die Aufnahme muss Routenwechsel und den 401-Redirect überleben und ist so ohne React testbar.
- Fortsetzen (nach Unterbrechung oder Reload) schreibt in einen **neuen Part**; ist der letzte Part noch leer (`chunks` 0), bleibt sein Index. Das funktioniert ohne Netz und ohne Server-Abfrage. Der Timer zählt über alle Parts weiter.
- Zusätze zum Plan: Bestätigungsdialog vor „Beenden“ (versehentliches Tippen beendet das Meeting endgültig), Hinweis bei stummgeschaltetem Mikrofon (`track.mute`), „Unterbrochen“-Zustand mit Fortsetzen-Button, wenn der Browser das Mikrofon kappt. „Lokal verwerfen“ gibt es nur bei `rejected`/`gap` und zweistufig. Stoppt jemand in den ersten Sekunden (`no_audio`), wird das leere Meeting gelöscht.
- Grenzen: Schlägt das Schreiben in IndexedDB fehl (Quota), stoppt die Aufnahme (siehe Review unten). Eine Aufnahme ohne Verbindung startet unter einer lokalen ID (`local-…`); die Chunks liegen im Speicher, ohne Uploader. Sobald das Netz da ist, legt `promote()` das Meeting an (Retry alle ≤ 5 s), schreibt Chunks und Session auf die echte ID um (erst kopieren, dann löschen, seriell zu den Chunk-Schreibzugriffen) und startet den Uploader. Das gilt auch nach einem Reload (Dialog) und bei „Beenden“ ohne Netz (`finalize` wartet auf `promote`). Der Titel wird dabei mitgegeben. Live-Transkript gibt es erst nach dem Anlegen.
- Tab-Sperre: Jede Aufnahme gehört genau einem Tab (Web Locks, `murmur-recording-<id>`, `ifAvailable`). Ein zweiter Tab sieht die Aufnahme weder im Dialog noch lädt er ihre Chunks hoch; stürzt der Tab ab, fällt die Sperre mit ihm weg. Ohne Web Locks (sehr altes Safari) gibt es keinen Schutz.
- Chunks ohne Session-Eintrag (Absturz zwischen den zwei Schreibzugriffen) werden beim Start über die Chunk-Schlüssel gefunden; `recover()` baut den Eintrag aus dem Server (Titel, MIME) nach, `phase: stopped`, damit nur „Beenden & verarbeiten“ angeboten wird. Die Dauer ist dann unbekannt, der Dialog zeigt sie nicht.
- Aufnahme-Indikator: Pille unter der App-Bar auf allen Seiten außer `/record` („Aufnahme läuft 0:08“, pausiert/unterbrochen/lädt hoch), Link zurück zur Aufnahme.
- Server-Dauer: `meeting.duration_s` bleibt `null`, bis der Worker normalisiert hat (MediaRecorder-WebM hat keine Dauer im Header, `ffprobe` liefert `N/A`; bekannte Entscheidung aus backend05). Geprüft wurde deshalb durch Dekodieren der Dateien auf dem Server.
- Im Browser geprüft (Edge/Chromium, `--use-fake-device-for-media-stream`, gesteuert per `playwright-core` aus dem Scratchpad, Backend mit `AUTH_MODE=dev`, 375–390 px): Aufnahme starten → 8 s → Netz aus (`setOffline`, 8 s: 3 Chunks in IndexedDB, Badge „Offline“) → Netz an (Queue leert sich in < 7 s) → Chunk-Uploads blockiert (3 Chunks ausstehend) → Reload → Wiederaufnahme-Dialog („3 Abschnitte werden noch hochgeladen“) → „Fortsetzen“ als Part 1 → 9 s → Beenden. Ergebnis auf dem Server: Part 0 = 30,42 s (10 Chunks), Part 1 = 8,64 s (3 Chunks), zusammen 39,1 s bei erwarteten 37,8–40,8 s; IndexedDB danach leer, Meeting `queued`. Der Reload verlor damit weniger als einen 3-s-Chunk.
- **Nicht** geprüft: echtes iPhone und Android (Wake Lock, Sperrbildschirm, `track.mute`/`ended`, Safari-MP4), Light/Dark und Desktop-Breiten, Reduced Motion nur per Code, die Live-Transkript-Anzeige gegen echte WLK-Daten (der Test-Server hatte kein WLK; der Dienst meldete keinen Text, die Anzeige blieb bei „Warte auf Sprache …“).
- Code-Review (silent-failure-hunter, react-reviewer) eingearbeitet: Chunk-Schreibzugriffe laufen seriell und die `seq` wird erst nach erfolgreichem Schreiben vergeben; scheitert IndexedDB dreimal, stoppt die Aufnahme (Zustand „unterbrochen“, Warnung), statt ein Loch im Part zu hinterlassen. Beim Fortsetzen prüft der Client zusätzlich, ob das Meeting noch offen ist und ob der Part auf dem Server schon Daten hat (sonst würde der Server „bekannte“ Chunks mit `200` verwerfen). Jeder Upload-Request hat ein 60-s-Timeout (eine hängende Verbindung blockiert die Queue nicht), `finish` 30 s. Ein Chunk, der nicht aus IndexedDB gelesen werden kann, hält die Queue an, statt übersprungen zu werden. „Lokal verwerfen“ ruft danach `finish` auf, damit bereits hochgeladenes Audio verarbeitet wird. Live-Transkript: Der Fehlerzustand des SSE-Streams wird angezeigt, es scrollt nur die Box, nicht die Seite. Dialoge: kein hängendes `busy`, die Verwerfen-Bestätigung gilt nur für die eigene Aufnahme.
- Nachträglich (nach dem Review): Der Umzug einer lokalen Aufnahme ist absturzsicher. Vor dem Umschreiben steht `promotedTo` im lokalen Session-Eintrag; beim nächsten Start setzt `findOrphans` den Umzug fort, statt ein zweites Meeting anzulegen (im Browser geprüft: kein zusätzlicher `POST /meetings`, die Chunks landen im vorhandenen Meeting). Der Timer ist eine eigene Komponente (`ElapsedTimer`), die Seite rendert nicht mehr viermal pro Sekunde neu. Die Reduced-Motion-Sorge zum Record-Button war unbegründet: `MotionConfig reducedMotion="user"` in `app.tsx` schaltet Scale-Animationen von `whileHover`/`whileTap` bereits ab.
- Navigation geändert: Das Dock hat jetzt drei gleich breite Spalten (Meetings · Aufnehmen · Hochladen), sodass der Aufnahme-Button exakt mittig sitzt (bei 360/390/768 px gemessen). Einstellungen ist ein Zahnrad-Button im Header (`AppBar`, 44 px, Label `nav.settings`).
- Offen: nichts aus dem Review.
- Biome meldet weiterhin nur die 5 bekannten `!important`-Warnungen.


---

## frontend06 – Datei-Upload

**Status:** ✅
**Ziel:** Vorhandene Audiodateien einreichen.

- [x] Dateiauswahl + Drag & Drop (Desktop), Prüfung von Typ/Größe (`/config.max_upload_mb`)
- [x] Upload in 5-MB-Slices über dasselbe Chunk-Protokoll und dieselbe Uploader-Logik (Wiederverwendung aus frontend05!), Fortschritt, Pause, Wiederaufnahme nach Reload
- [x] Titel aus Dateiname vorbelegen

**Akzeptanz:** 500-MB-Datei; ein Abbruch per Reload setzt beim nächsten Öffnen an der richtigen Stelle fort.

**Notizen:**
- Neu: `features/upload/` mit `file-upload.ts` (reines TS: Dateiprüfung, `sliceStore`, `FileUploadController`), `upload-store.ts` (IndexedDB), `use-file-upload.ts` (Hook, `useConfig`), `upload-page.tsx`. Die Route `/upload` zeigt die Seite statt des Platzhalters. `formatBytes` in `lib/format.ts`. Keine neue Dependency, keine neue Konfiguration.
- Wiederverwendung: Es gibt **keinen zweiten Uploader**. Die `Uploader`-Klasse aus `recorder/uploader.ts` bekommt einen `ChunkStore`, der die Datei selbst ist (`sliceStore`: Part 0, ein Chunk je 5-MB-Slice über `Blob.slice`, `putChunk` verboten, `deleteChunk` ohne Wirkung). Reihenfolge, Retry, Offline, 409 und Timeouts kommen damit unverändert aus frontend05. Einzige Änderung am Recorder: `postFinish` wird exportiert und von beiden Seiten benutzt.
- Nichts wird in IndexedDB kopiert. Gespeichert wird nur ein kleiner Eintrag (`UploadRecord`: Meeting-ID, Name, Größe, `lastModified`, MIME, Slice-Größe) in einer **eigenen Datenbank** (`murmur-uploads`). Ein zweiter Object Store in der Recorder-DB ginge mit `idb-keyval` nicht, und Einträge im Recorder-Store würden im Wiederaufnahme-Dialog als Aufnahmen auftauchen. Der Eintrag wird vor dem ersten Slice geschrieben.
- Wiederaufnahme: Eine `File` überlebt einen Reload nicht in allen Browsern. Nach dem Reload zeigt die Seite „Unvollständige Uploads“; der Nutzer wählt dieselbe Datei erneut, sie wird gegen Name, Größe und Änderungsdatum geprüft (sonst `wrongFile`). Ab wo es weitergeht, entscheidet **immer der Server** (`GET /parts/0` → `next_seq`), nicht der lokale Zustand. Dasselbe gilt für Pause → Fortsetzen und für Wiederholen nach Fehlern. Ein abgebrochener Request ist harmlos: Der Server schneidet den Part auf die zuletzt bestätigte Größe zurück.
- Pause schließt den Uploader (laufender Request wird abgebrochen); Fortsetzen baut einen neuen. Stall (`auth`/`rejected`/`gap`) und Fehler landen im Zustand „pausiert“ mit Meldung, „Fortsetzen“ ist der Retry. 404/409 vom Server (Meeting weg oder schon abgeschlossen) verwerfen den lokalen Eintrag (`gone`). „Abbrechen“ (mit Bestätigung) und „Verwerfen“ löschen das Meeting auf dem Server (best effort) und den Eintrag. Tab-Sperre wie bei Aufnahmen (Web Locks, `murmur-upload-<id>`).
- Der Upload läuft in einem Modul-Singleton (wie der Recorder) und überlebt Routenwechsel; fertig → Navigation zu `/m/<id>`. `beforeunload`-Warnung nur, solange gesendet wird.
- Typ-Prüfung: `file.type` (audio/video) oder, wenn der Browser ihn leer lässt, die Endung (gleiche Liste wie `storage._MIME_EXT` im Backend). Größe gegen `max_upload_mb`, leere Dateien werden abgelehnt.
- Grenze: Es gibt eine Datei zur Zeit je Tab (`ponytail`-Kommentar im Code); eine Warteschlange mehrerer Dateien wäre eine Schleife um `start`.
- Tests: 11 Vitest-Tests (`file-upload.test.ts`) mit Fake-Server nach Chunk-Protokoll: Reihenfolge und Finish, Eintrag vor erstem Slice, Fortsetzen ab `next_seq`, falsche Datei, Pause → Fortsetzen ohne Doppel und Lücke, Meeting weg, Verwerfen. Gesamt 59 Tests grün.
- Im Browser geprüft (Edge/Chromium über `playwright-core`, Backend mit `AUTH_MODE=dev` und eigenem `DATA_DIR`, 390 px): per ffmpeg erzeugte WAV mit 522.144.078 Bytes (100 Slices). Titel „big-test“ vorbelegt → Start → Pause bei 8 % (0 Requests in 2,5 s) → Fortsetzen → **Reload bei 13 %** → Seite zeigt den unvollständigen Upload; Server hatte 14 Slices (73.400.320 Bytes, exakt 14 × 5 MiB) → fremde Datei wird abgelehnt → richtige Datei gewählt: der erste PUT ist Slice 14, danach genau 86 weitere → Navigation zu `/m/<id>`. Die Datei auf dem Server ist **SHA-256-identisch** zur Quelle, der IndexedDB-Eintrag ist danach leer. Der ganze Lauf dauerte lokal ca. 20 s.
- **Nicht** geprüft: Safari/iOS und Firefox, echtes Netz mit Abbrüchen mitten im Slice (nur per Test-Fake), Drag & Drop per Maus (der Handler teilt sich den Code mit der Dateiauswahl, getestet wurde die Auswahl), Light/Dark und Desktop-Breiten, Bedienung per Screenreader.
- Biome meldet weiterhin nur die 5 bekannten `!important`-Warnungen.

---

## frontend07 – Meeting-Detail, Transkript & Sprecher

**Status:** ✅
**Ziel:** Status verfolgen, Transkript lesen, Sprecher benennen.

- [x] Detail-Screen mit Tabs „Protokoll“ · „Transkript“ · „Sprecher“; Kopf mit Titel (inline editierbar), Datum, Dauer
- [x] Status-Timeline (Hochgeladen → Transkription → Sprecher → Zusammenfassung → Fertig) mit Live-Updates per SSE, Fehlerzustand + „Erneut versuchen“
- [x] Transkript: virtualisierte Liste, farbige Sprecher-Avatare, Zeitstempel, Suche im Text; Audio-Player (sticky) mit Sync (Klick auf Segment → springen, aktuelles Segment hervorgehoben); Hinweis, wenn Audio bereits gelöscht
- [x] Sprecher: Karte je Sprecher mit Redeanteil, Beispielzitaten, Hörprobe, LLM-Vorschlag (übernehmen mit einem Tap), Namensfeld mit AD-Autocomplete (`/directory/search`)

**Akzeptanz:** Nutzer kann App während der Verarbeitung schließen, wieder öffnen und sieht den korrekten Status; Umbenennen wirkt sofort in Transkript und Protokoll.

**Notizen:**
- Neu: `features/meeting-detail/` mit `meeting-detail.ts` (Queries, SSE-Hook, Mutationen), `detail-page.tsx` (Kopf mit inline editierbarem Titel, Tabs per `?tab=`), `status-timeline.tsx`, `audio-bar.tsx`, `transcript-tab.tsx`, `speakers-tab.tsx`; dazu `lib/speakers.ts` (`speakerName`, `replaceSpeakerRefs` für `@A`, wird in frontend08 für das Protokoll genutzt) und `subscribeEvents` in `lib/sse.ts` (`subscribeLive` bleibt als Wrapper). Neue Dependency: `@tanstack/react-virtual` (Virtualisierung der Transkriptliste, gleiches Ökosystem wie TanStack Query).
- **Backend-Ergänzung:** `GET /meetings/{id}/transcript` stand in architecture.md §4, existierte aber nicht. Jetzt als schlanke, nur lesende Route in `routes/meetings.py` (Segmente nach `idx`, leer vor der Transkription), mit Test und Zeile in der Ownership-Matrix. `api-types.ts` neu erzeugt.
- SSE: Solange das Meeting nicht `done` ist, hält die Seite einen `EventSource` offen. Der Server schickt zuerst einen Snapshot, deshalb zeigt eine neu geöffnete Seite sofort den echten Stand. Bei jedem Statuswechsel werden Transkript, Sprecher und die Liste neu geladen. `done` schließt die Verbindung.
- Timeline: Das Backend kennt „Sprecher unterscheiden“ nicht als eigenen Status; der Schritt gilt als erledigt, sobald `summarizing` läuft. Bei `failed` weiß das Backend nicht, wo es scheiterte; die Timeline zeigt nur „Hochgeladen“ als sicher und darunter Fehlertext (`meeting.error`) und „Erneut versuchen“ (`POST /retry`).
- Transkript: Fensterbasierte Virtualisierung (variable Zeilenhöhe per `measureElement`), Sprecherkopf nur beim Wechsel, Suche über Text und Sprechername (Treffer sind sofort gefiltert), aktuelles Segment per Binärsuche (`activeSegment`, Vitest), Klick springt und startet das Audio. Die Liste scrollt der Wiedergabe nur nach, wenn das aktuelle Segment außerhalb des Sichtbaren liegt. Ist das Audio gelöscht (`audio_deleted_at`), zeigt der Player einen Hinweis und Zeilen sind reiner Text.
- Sprecher: Karte mit Redeanteil, Zitaten, „Anhören“ (längstes Segment des Sprechers), LLM-Vorschlag mit „Übernehmen“ (ein Tap) und Namensfeld. Das AD-Autocomplete ist ein natives `<datalist>` mit entprellter `/directory/search`-Abfrage (ab 2 Zeichen; Fehler bedeuten nur „keine Vorschläge“). Umbenennen schreibt die PUT-Antwort in den Query-Cache, Transkript und Karten lesen daraus: wirkt sofort überall.
- Der Protokoll-Tab ist bis frontend08 ein Platzhalter (`ponytail`-Kommentar im Code).
- Im Browser geprüft (Chromium im Browser-Pane, Backend `AUTH_MODE=dev`, 390 px): `tts_meeting.ogg` hochgeladen, Seite während der Verarbeitung geöffnet und neu geladen (Status stimmt jedes Mal, SSE-Snapshot), Timeline lief live bis „Protokoll schreiben“; Transkript zeigt 3 Segmente mit Sprechern, Klick auf Segment: Audio springt auf 13,7 s, spielt, Segment hervorgehoben; Umbenennen von Sprecher A erscheint sofort im Transkript; fremder Nutzer sieht „Meeting nicht gefunden“; ein fehlgeschlagenes Meeting zeigt Fehlertext, „Erneut versuchen“ reiht es neu ein (Status „Wartet“).
- **Nicht** geprüft: `sample_speech.wav` ist mit 3 s zu kurz für WhisperLiveKit („keine Sprache erkannt“, Meeting scheitert, das war zugleich der Test für den Fehlerzustand); stattdessen wurde `tts_meeting.ogg` benutzt. Das Meeting blieb im Test lange in „Protokoll schreiben“, daher wurden Vorschlagskarte („Übernehmen“) und fertiges Meeting nur per Code/Test, nicht visuell gesehen. Außerdem nicht geprüft: echtes AD-Autocomplete (Dev-Modus liefert `[]`), Screenshots (Pane war versteckt, Prüfung per DOM), iOS/Android, Light/Dark, Desktop-Breiten.
- Hinweis: `test_worker_kill.py` scheiterte einmal im Gesamtlauf und besteht allein (auch auf dem alten Stand); wahrscheinlich ein Timing-Flake unter Last.
- Biome meldet weiterhin nur die 5 bekannten `!important`-Warnungen.

---

## frontend08 – Protokoll-Ansicht

**Status:** ✅
**Ziel:** Das Ergebnis schön und nachvollziehbar darstellen.

- [x] Abschnitte:
  - Zusammenfassung (Markdown)
  - Themen
  - Beschlüsse
  - Aufgaben (Wer/Was/Bis als Karten)
  - Offene Punkte
  - Nächste Schritte
  - Leere Abschnitte werden ehrlich als „Keine … erkannt“ angezeigt
- [x] `@A` → Sprechername (Helper, auch für Transkript genutzt)
- [x] Beleg-Chips an jedem Eintrag → springt ins Transkript zur Stelle (und spielt Audio ab)
- [x] Aktionen: PDF öffnen/teilen (Web Share API, wo verfügbar), „Per Mail senden“ (nur wenn `mail_enabled`), „Neu generieren“ (mit Bestätigung), Kopieren als Text
- [x] Sanfte Einblend-Animationen beim ersten Anzeigen des fertigen Protokolls

**Akzeptanz:** Alle Belege führen zur richtigen Transkriptstelle; PDF lässt sich auf iOS/Android öffnen bzw. teilen.

**Notizen:**
- Neu: `features/summary/` mit `summary.ts` (Queries, Regenerate/Mail, `parseRef`, `protocolText` für „Kopieren“; Vitest), `summary-view.tsx` (Abschnitte, Karten, Beleg-Chips, Aktionen), `markdown.tsx`. Der Protokoll-Tab in `detail-page.tsx` ersetzt den Platzhalter. Keine neue Dependency.
- Markdown: winziger eigener Renderer (Absätze, `- `-Listen, `**fett**`, `*kursiv*`), der nur React-Knoten erzeugt, nie HTML (`ponytail`-Kommentar: vollständiger Parser erst bei Bedarf). Sprecherplatzhalter (`@A`) werden über `replaceSpeakerRefs` ersetzt, ein unbekanntes `@Z` bleibt stehen.
- Beleg-Chips (`S0042` → Segment 42, Anzeige = Startzeit): Klick wechselt auf den Transkript-Tab, scrollt zur Stelle und spielt das Audio ab. Ist das Audio gelöscht, wird die Stelle nur markiert. Refs ohne bekanntes Segment erzeugen keinen Chip. Touch-Ziel 44 px über ein `::before`, der Chip selbst bleibt klein.
- Leere Abschnitte: „Keine … erkannt“, je Abschnitt ein eigener Schlüssel (Grammatik DE). Aufgaben: Wer/Bis wann als Karte, fehlende Werte als „Nicht genannt“ / „Keine Frist genannt“.
- Aktionen: PDF per Web Share (Datei), wo `navigator.canShare({files})` geht, sonst Link „PDF öffnen“ (neuer Tab, Cookie-Auth); „Per Mail senden“ nur bei `mail_enabled` (`GET /config`); „Neu generieren“ mit Bestätigungsdialog (`POST /summary/regenerate`, danach läuft die Timeline, SSE lädt das Protokoll bei Statuswechsel neu); „Als Text kopieren“.
- Einblenden: `Reveal` pro Abschnitt, gestaffelt, nur beim ersten Anzeigen je Meeting und Sitzung (Modul-Set `revealed`); `prefers-reduced-motion` greift über `MotionConfig`.
- Bugfix (aufgedeckt beim Durchklicken): `useSpeakerNames` lieferte bei jedem Render ein neues Objekt, dadurch wurden die Transkript-Zeilen ständig neu berechnet. Jetzt `useMemo`. Der Scroll zur Stelle richtet sich nach dem Messen der Zeilen noch einmal aus (`scrollIntoView`).
- Backend: neue Fehlercodes `summary_not_found`, `mail_disabled`, `no_email`, `mail_failed` in `errors.*` (EN/DE) ergänzt; `detail.protocolSoon` entfällt.
- Im Browser geprüft (375 px, isoliertes Backend mit dem 1002-Segment-Meeting aus backend08 und handgebautem Protokoll, 29 Belege): kein Überlauf, Aktionsknöpfe 44 px, Mail-Knopf ohne SMTP korrekt ausgeblendet. **Alle 29 Chips markieren das richtige Segment.** Kurzes Meeting mit echtem Audio: Chip springt auf 13,7 s und spielt. Leeres Protokoll: alle sechs „Keine … erkannt“. „Neu generieren“: Dialog, Status wechselt, echtes LLM schreibt neu, Seite aktualisiert sich selbst.
- Danach bei sichtbarem Pane (echte Frames und Scroll-Events) alle 29 Chips erneut durchgeklickt: jedes markiert das richtige Segment, 28 stehen exakt mittig im Bild, das letzte Segment des Meetings liegt am Dokumentende und kann nicht zentriert werden (alle im Bild). Der frühere Versatz kam vom versteckten Pane.
- **Nicht** geprüft: Web Share und PDF-Öffnen auf iOS/Android (nur der Link-Zweig im Code), Mailversand (kein SMTP), Light-Theme, Desktop-Breiten, Screenreader.
- Biome meldet weiterhin nur die 5 bekannten `!important`-Warnungen.

---

## frontend09 – Einstellungen, PWA-Feinschliff, Qualität

**Status:** ✅
**Ziel:** Release-reifes Frontend.

- [x] Settings: Sprachwahl (Englisch / Deutsch, „Automatisch“ = Browser), wirkt sofort und bleibt gespeichert
- [x] Settings: „Protokoll nach dem Meeting per Mail“ (Toggle, nur sichtbar wenn `mail_enabled`), Anzeige Mailadresse, Info zur Audio-Aufbewahrung, Logout, App-Version
- [x] Settings → „API-Zugänge“:
  - Tokens auflisten (Name, Präfix, erstellt, zuletzt genutzt, läuft ab)
  - Token anlegen (Klartext einmalig mit Kopier-Button und Warnhinweis)
  - Token widerrufen
  - Link auf `docs/api.md` bzw. `/docs`
- [x] Install-Hinweis (Android `beforeinstallprompt`, iOS Anleitung „Zum Home-Bildschirm“), Update-Hinweis bei neuer Version (`registerType: 'prompt'`)
- [x] Offline-Zustand: App-Shell lädt, Aufnahme funktioniert offline (Chunks werden gepuffert), klarer Offline-Banner
- [x] Barrierefreiheit (Screenreader-Labels, Fokus-Management in Dialogen), Lighthouse ≥ 90 in allen Kategorien
- [x] i18n-Abnahme: App in beiden Sprachen komplett durchklicken, keine hartcodierten Texte (Suche nach Text in JSX/`aria-label`), keine fehlenden Schlüssel, Layout hält auch längere deutsche Texte aus
- [x] Bundle-Check (keine unnötigen Deps, Code-Splitting pro Route, Kataloge pro Sprache lazy laden)
- [x] Dockerfile-Frontend-Stage final, Build landet in `app/static`

**Akzeptanz:** Lighthouse-Werte erreicht; PWA auf Android und iOS installiert und nutzbar.

**Notizen:**
- Backend: `GET /config` liefert zusätzlich `audio_retention_days` (additiv) für den Aufbewahrungshinweis. Das SPA-Fallback setzt `Cache-Control`: `assets/*` `immutable`, sonst `no-cache` (sonst bleibt ein altes `index.html` hängen). Beides mit Tests.
- Sprache: `setLanguage("auto")` löscht die gespeicherte Wahl. `en` liegt im Haupt-Bundle (Quelle, Fallback, Typen), jeder weitere Katalog ist ein eigener Chunk (`import.meta.glob`, eine neue Sprache braucht weiter nur eine JSON-Datei). `main.tsx` rendert erst nach dem Laden des Katalogs, damit kein englischer Blitzer entsteht.
- Token-Klartext lebt nur im State des Dialogs und ist nach „Fertig“ weg; die Liste zeigt nur das Präfix (Vitest prüft beides). Der Link „API-Dokumentation“ zeigt auf `/docs` (Swagger). `/docs` und `/openapi.json` sind im Dev-Proxy und von der SW-Navigation ausgenommen.
- PWA: Update-Hinweis erscheint nicht während einer Aufnahme. Der Install-Hinweis schwebt nur auf der Übersicht über der Bottom-Nav: Als Banner im Fluss kam er (spätes `beforeinstallprompt`) erst nach dem Rendern, schob die Seite nach unten und wurde zum LCP-Element. Abgelehnt = `localStorage`, kommt nicht wieder.
- Offline: Bisher endete ein Kaltstart ohne Netz in „Murmur ist nicht erreichbar“, die Aufnahme war nicht erreichbar. Jetzt öffnet `RequireAuth` bei Netzfehler die App (`/auth/me` mit `networkMode: "always"`, ohne Retry); 401 führt weiter zum Login. Geprüft mit DevTools-Offline: Kaltstart auf `/record` zeigt die Aufnahmeseite in < 1 s aus dem SW-Cache; Banner bei `offline`-Event. Die Aufnahme selbst offline wurde in frontend05 geprüft und nicht erneut (kein Mikrofon im Test-Chrome).
- Performance: Routen per `lazy`, `LazyMotion` + `m` (Motion-Features als eigener Chunk, ca. −32 kB gzip im Start-Bundle), die erste Seite nach dem Laden ohne Einblend-Animation (verzögerte sonst das LCP), Login-Titel nur Slide statt Fade, `/auth/me` und das Meeting der Detailseite starten parallel zum Seiten-Chunk, Latin-Schriften per `preload`, Platzhalter für die Aufbewahrungs-Karte (CLS 0,074 → 0). Nicht-lateinische Font-Subsets werden nicht mehr vorab gecacht (Precache 1053 → 964 KiB).
- Kontrast: `--color-primary-text` (Dark `#a78bfa`, Light `#6d28d9`) für kleinen Primärtext; `#8b5cf6` auf Flächen verfehlt AA (gefunden am Doku-Link und an den Beleg-Chips).
- Lighthouse 13 (mobil, simuliertes Throttling, `vite preview` des Produktions-Builds, Backend mit `AUTH_MODE=dev`), zwei Läufe je Route, Perf/A11y/BP/SEO: `/login` 93–95/100/96/100, `/` 94–100/100/100/100, `/settings` 92–100/100/100/100, `/record` 93–98/100/100/100, `/upload` 91–98/100/100/100, `/m/:id` 90–100/100/100/100. Login-BP 96 kommt vom erwarteten 401 auf `/auth/me` im abgemeldeten Zustand. Die Kategorie „PWA“ gibt es in Lighthouse 13 nicht mehr. Vor den Korrekturen: Settings A11y 96 (Kontrast), Perf je Route 0,80–0,91 mit großer Streuung.
- Lighthouse lief als `npx lighthouse@13` (nicht im Projekt). Gegen den Docker-Stack (Caddy, interne CA) ließ es sich headless nicht messen (Zertifikats-Interstitial), daher `vite preview`.
- Docker: `docker compose up --build` liefert die PWA (`/`, Deep-Links, `manifest.webmanifest`, `sw.js`, `/docs`, `/api/health` über Caddy geprüft). Frontend-Stage baut auf `$BUILDPLATFORM` (nur statische Dateien).
- **Nicht geprüft:** Installation auf echten Android- und iOS-Geräten (keine Geräte in dieser Session). Install-Prompt in Chromium und iOS-Hinweistext sind gebaut, der Prompt erschien in Chrome.
- `tests/test_worker_kill.py` hängt von der echten LLM-Latenz ab (die `.env` gelangt in den Subprozess). Er scheiterte in dieser Session mehrmals am 60-s-Timeout (Meeting hing in „Analysiere Sprecher“), im finalen Lauf war er grün. Kandidat für einen LLM-Mock im Subprozess.
- Code-Review (Subagent): Den Token-Klartext hielt zusätzlich der Mutation-Cache. Jetzt `create.reset()` beim Schließen. Ein fehlgeschlagener Katalog-Download wurde als leeres Bundle gemerkt und nie wiederholt; jetzt wird er beim nächsten Wechsel neu geladen.
