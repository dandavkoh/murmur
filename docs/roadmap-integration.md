# Roadmap Integration

Start erst, wenn **frontend09** ✅ ist. Pro Session **genau eine Phase**. Nach Abschluss die Checkboxen abhaken, `Status` auf ✅ setzen und Abweichungen unter „Notizen“ festhalten.

Status-Legende: ⬜ offen · 🟨 in Arbeit · ✅ fertig

---

## integration01 – Full-Stack-Docker & HTTPS

**Status:** ✅
**Ziel:** Der Drei-Befehle-Betrieb funktioniert auf einem frischen Host.

- [x] Ein Image (`Dockerfile` Root), das Frontend-Build und Backend enthält; `compose.yaml` mit `app` + `caddy`; Profil `asr` (WLK aus `external/WhisperLiveKit`, GPU) getestet oder dokumentiert
- [x] Caddy: `tls internal` (Root-CA-Export und Installation auf iOS/Android im README beschrieben) und eigenes Zertifikat via `CADDY_TLS`
- [x] `compose.dev.yaml` startet Backend (Reload) + Frontend (HMR) zusammen
- [x] `scripts/smoke.sh`: Login (Dev-User) → Upload `sample_speech.wav` → wartet auf `done` → prüft Summary und PDF
- [x] README-Abschnitte Quickstart/Docker gegen die Realität geprüft und korrigiert

**Akzeptanz:** Auf einer frischen VM: `git clone --recurse-submodules`, `cp .env.example .env`, `.env` anpassen, `docker compose up --build`. Danach läuft `scripts/smoke.sh` grün, und die App ist per Handy über HTTPS nutzbar.

**Notizen:**
- Geprüft wie ein neuer Nutzer (Windows 11, Docker 29.1): frischer Klon von GitHub mit `--recurse-submodules` in ein Temp-Verzeichnis, `cp .env.example .env`, nur `PUBLIC_HOST`, `SESSION_SECRET` und die Anmeldung gesetzt, `docker compose up --build`. Beide Container starten, `app` healthy, läuft als uid 10001; PWA unter `https://<PUBLIC_HOST>/`, `http://` leitet per 308 um, `/api/health?deep=1` meldet db/wlk/llm ok. Root-CA-Export per `docker compose cp` funktioniert, `curl --cacert` vertraut ihr.
- **Abweichung Anmeldung:** Getestet mit `AUTH_MODE=dev` + `DEV_USERS` statt LDAP, weil das Service-Account-Passwort nicht in die Agent-Session gehört. `PUBLIC_HOST=localhost`, da kein DNS-Eintrag für den Testrechner existiert. Der Handy-Test über HTTPS (inkl. CA-Installation auf iOS/Android) steht noch aus und gehört in die Gerätematrix von integration03.
- **Abweichung Smoke-Datei:** `scripts/smoke.sh` lädt `tts_meeting.ogg` statt `sample_speech.wav` hoch. Letztere ist ein 3-s-Testton ohne Sprache (siehe backend04/05), das echte WLK liefert dafür 0 Segmente, und das Meeting endet korrekt als „keine Sprache erkannt“. Mit `tts_meeting.ogg` gegen echtes WLK + LLM: grün in ~1,5 min (Summary + PDF geprüft, Test-Meeting wird gelöscht). Andere Datei per `SMOKE_FILE`/`SMOKE_MIME`.
- Eigenes Zertifikat geprüft: selbst erzeugtes `cert.pem`/`key.pem` in `./certs/`, `CADDY_TLS=/certs/cert.pem /certs/key.pem` in `.env` (ohne Anführungszeichen), Caddy liefert es aus. `scripts/backup.sh` gegen den laufenden Stack: Tar mit `murmur.db`, `audio/`, `pdf/`.
- `compose.dev.yaml` geprüft: Vite (HMR) auf :5173 mit `/api`-Proxy, uvicorn lädt bei Änderungen in `backend/app` neu. Caddy startet dabei mit.
- Profil `asr` nur dokumentiert, nicht gebaut (Testrechner hat eine GT 1030 mit 2 GB, zu klein für `medium` + Diarisierung). `docker compose --profile asr config` ist gültig, Port 8000 und `--diarization` passen zum WLK-Submodul.
- README-Korrekturen: Hinweis „PWA folgt mit den Frontend-Phasen“ entfernt, Pflichtwerte und `SESSION_SECRET`-Erzeugung ergänzt, DNS/Ports-Voraussetzung, Windows-Klon braucht `core.longpaths` (verschachteltes Untermodul in WhisperLiveKit), Root-CA-Installation für iOS/Android/Desktop, `asr`: `WLK_BASE_URL` vor dem Start setzen und NVIDIA Container Toolkit, Smoke-Test, Caddy läuft auch im Dev-Override, Skriptliste.
- Windows-curl (schannel) braucht `--ssl-no-revoke` bei der eigenen CA, steht im README.

---

## integration02 – End-to-End-Tests

**Status:** ✅
**Ziel:** Automatisierte Absicherung der Kern-Flows.

- [x] Playwright in `e2e/` (Chromium, Mobile-Viewport), läuft gegen den Dev-Stack mit `AUTH_MODE=dev`
- [x] Fake-Mikrofon: `--use-fake-device-for-media-stream --use-file-for-fake-audio-capture=sample_speech.wav`
- [x] Szenarien:
  - Login
  - Aufnahme 60 s → Stopp → Status bis `done` → Protokoll sichtbar
  - Upload
  - Sprecher umbenennen → Name im Protokoll
  - PDF-Download
  - Löschen
- [x] Sicherheits-Szenario: User B öffnet die URL eines Meetings von User A → „nicht gefunden“
- [x] Headless-Client-Szenario: Token in der UI anlegen → `scripts/upload.sh` lädt eine Datei hoch → Meeting erscheint in der PWA des Token-Besitzers → Token widerrufen → Skript bekommt 401
- [x] Wiederaufnahme-Szenario: Reload während der Aufnahme → Fortsetzen-Dialog → vollständiges Audio
- [x] Ziel `npm run e2e` (bzw. Task in VS Code), Doku im README

**Akzeptanz:** Alle Szenarien laufen lokal reproduzierbar grün (gegen echte WLK/LLM im Firmennetz oder mit `fake_wlk` + LLM-Mock-Konfiguration).

**Notizen:**
- Aufbau: `e2e/` ist ein eigenes kleines npm-Paket (nur `@playwright/test`). Playwright startet zwei Webserver: Vite-Devserver (:5180, `/api`-Proxy) und `e2e/stack.py` (:8765) = Backend mit `AUTH_MODE=dev` (`alice`, `bob`) plus `FakeWLK` aus `backend/tests/fake_wlk.py`, frische Temp-DB pro Lauf. Ein Worker, keine Retries: grün heißt wirklich grün.
- **LLM-Mock ohne Backend-Änderung:** `LLM_EXTRA_PARAMS={"mock_response": "<json>"}` – LiteLLM antwortet selbst, der Code-Pfad ist derselbe wie in Produktion (inkl. `ground()`, Refs auf S0000–S0002). Eine Antwort bedient Sprecher- und Protokollschritt (Pydantic ignoriert die jeweils fremden Felder).
- **Abweichung Backend im Docker-Image:** Auf dem Windows-Testrechner fehlen die WeasyPrint-Libs (GTK/Pango), das PDF-Szenario lieferte lokal 500. `e2e/start-backend.js` baut daher per Default das App-Image und startet `stack.py` darin (aktuelle `backend/app`, `backend/tests` gemountet); `E2E_BACKEND=local` nutzt `uv` direkt. Der Container wird per `globalTeardown` entfernt, weil Playwright unter Windows nur die Docker-CLI beendet.
- Fake-Mikrofon: `--use-file-for-fake-audio-capture=backend/tests/fixtures/sample_speech.wav` (3-s-Ton in Schleife). Inhaltlich egal, weil das Fake-WLK feste Segmente liefert; geprüft wird die Pipeline, nicht die Erkennung (das macht `scripts/smoke.sh` gegen echtes WLK/LLM).
- Login wird einmal über die UI getestet, sonst per `POST /api/auth/login` im Browser-Kontext (schneller, gleiche Cookies). Meetings für Umbenennen/PDF/Löschen/Sicherheit werden per API wie `upload.sh` angelegt; das Upload-Szenario selbst läuft über die UI.
- Wiederaufnahme: geprüft, dass Teil 0 und Teil 1 auf dem Server liegen (`bytes > 0`, `closed`) und `duration_s` ≥ Aufnahmezeit − 5 s. Beim Reload geht bis zu ein Timeslice (`CHUNK_MS` = 3 s) verloren, das ist so entworfen (recorder-controller.ts).
- Sicherheit: User B bekommt in der PWA „Meeting not found“, zusätzlich 404 auf Detail, Summary, PDF, Transcript, Speakers; seine Liste bleibt leer.
- Headless: `scripts/upload.sh` läuft über Git Bash (unter Windows sonst evtl. WSL-`bash`; `E2E_BASH` überschreibt), `POLL_SECONDS=1`. Nach dem Widerruf scheitert das Skript mit `curl: (22) … 401`.
- Reproduzierbarkeit: 3 Läufe direkt hintereinander, jeweils 9/9 grün (je ca. 3 min).

---

## integration03 – Praxis- & Langzeittests

**Status:** 🟨
**Ziel:** Nachweis, dass reale Meetings funktionieren.

- [ ] Gerätematrix: iPhone (Safari + installierte PWA), Android (Chrome + PWA), Desktop (Chrome/Edge). Ergebnisse als Tabelle in „Notizen“.
- [ ] Langzeit: echte Aufnahme ≥ 3 h; Speicher/CPU von `app` beobachten; Transkriptions- und Summary-Dauer notieren
- [ ] Störfälle:
  - WLAN aus/an während der Aufnahme
  - App-Kill
  - Server-Neustart während `transcribing`
  - WLK nicht erreichbar → Retry → Erfolg
- [ ] Qualitätsreview von 3 echten Protokollen mit Fachanwender (Halluzinationen? fehlende Aufgaben?) → Prompt-Anpassungen in `backend/app/prompts/`
- [ ] Sinnvolle Defaults (`LLM_CONTEXT_TOKENS`, Chunk-Größen, Timeouts) anhand der Messungen festlegen

**Akzeptanz:** Alle Störfälle enden ohne Datenverlust; Fachanwender bewertet die Protokolle als brauchbar.

**Notizen:**

### Manuelle Test-Checkliste (Nutzer)

Ergebnis: ✅ ok · ⚠️ geht, mit Mangel · ❌ Fehler · – nicht anwendbar. „Bemerkung“: Gerät/OS-Version, Auffälligkeiten, Meeting-ID.
Vorbereitung: Produktivstack per HTTPS (Caddy), Root-CA auf den Geräten installiert, eigenes AD-Konto. Nach jedem Test im Meeting prüfen: Dauer stimmt mit der Uhr überein (± 5 s), Transkript ohne Lücke an der Störstelle, Audio abspielbar bis zum Ende.

**A. Gerätematrix** (je Zeile ein kurzes Meeting von 3–5 min, zwei Personen sprechen)

| # | Prüfpunkt | iPhone Safari | iPhone PWA | Android Chrome | Android PWA | Desktop Chrome | Desktop Edge | Bemerkung |
|---|---|---|---|---|---|---|---|---|
| A1 | Login (AD), Sitzung bleibt nach App-Neustart erhalten | | | | | | | |
| A2 | PWA installieren („Zum Home-Bildschirm“ / Installieren), Icon + Splash | | | – | | – | | |
| A3 | Mikrofon-Freigabe, Pegelanzeige bewegt sich | | | | | | | |
| A4 | Aufnahme 5 min, Display bleibt an (Wake Lock) | | | | | | | |
| A5 | Live-Transkript erscheint während der Aufnahme (Text + Sprecher) | | | | | | | |
| A6 | Bildschirm sperren 1 min während Aufnahme → entsperren: Aufnahme lief weiter / Hinweis „unterbrochen“ verständlich | | | | | | | |
| A7 | Anruf / andere App mit Mikrofon während Aufnahme → Verhalten notieren | | | | | | | |
| A8 | Beenden → Status-Timeline bis „Fertig“, Protokoll sichtbar | | | | | | | |
| A9 | Datei-Upload (Sprachmemo / m4a vom Gerät) | | | | | | | |
| A10 | Audio-Player: Klick auf Segment springt an die Stelle | | | | | | | |
| A11 | PDF öffnen/teilen, Mail kommt an (falls SMTP aktiv) | | | | | | | |
| A12 | Sprecher umbenennen, Vorschlag übernehmen | | | | | | | |
| A13 | Light/Dark-Modus und Sprache DE/EN umschalten | | | | | | | |

**B. Langzeitaufnahme ≥ 3 h** (ein echtes Meeting oder Raum mit Radio/Podcast; Gerät am Ladekabel)

| # | Messwert / Prüfpunkt | Ergebnis | Bemerkung |
|---|---|---|---|
| B1 | Gerät, Browser/PWA, Dauer der Aufnahme (Uhr) | | |
| B2 | Akku-/Wärmeverhalten, Display blieb an | | |
| B3 | Upload-Rückstand am Ende (Badge „ausstehend“) und Zeit bis „hochgeladen“ | | |
| B4 | Dauer im Meeting = Uhrzeit-Dauer (± 5 s) | | |
| B5 | Zeitstempel: Start/Beenden „transcribing“, „summarizing“, „done“ (Status-Timeline oder Log) | | |
| B6 | Während der Verarbeitung: `docker stats murmur-app-1` (RAM-Spitze, CPU) | | |
| B7 | Transkript: Lücken? Wiederholungen? Sprecher plausibel? | | |
| B8 | Protokoll vollständig über die ganze Länge (auch Themen der letzten Stunde)? | | |

**C. Störfälle** (jeweils während einer laufenden Aufnahme, ca. 3 min davor und danach weitersprechen)

| # | Störfall | Erwartung | iPhone | Android | Desktop | Bemerkung |
|---|---|---|---|---|---|---|
| C1 | WLAN aus 2 min, dann an (mobil: Flugmodus) | Banner „Offline“, Aufnahme läuft, Rückstand wird danach hochgeladen, kein Loch | | | | |
| C2 | WLAN aus, Aufnahme **offline beendet**, später WLAN an | Upload startet von selbst, Meeting wird verarbeitet | | | | |
| C3 | Aufnahme **offline gestartet** (Kaltstart ohne Netz) | Aufnahme möglich, Meeting entsteht beim Online-Gehen | | | | |
| C4 | App-Kill (aus App-Switcher wischen) nach 3 min, neu öffnen | Dialog „Aufnahme fortsetzen“ → neuer Abschnitt; nur der letzte ≤ 3-s-Chunk fehlt | | | | |
| C5 | Tab/Browser schließen (Desktop), neu öffnen | wie C4 | – | – | | |
| C6 | Gerät-Neustart während Aufnahme, danach App öffnen | Puffer aus IndexedDB wird hochgeladen | | | | |
| C7 | Server-Neustart während `transcribing` (`docker compose restart app`) | Meeting läuft nach Neustart weiter bis „Fertig“ (automatisiert geprüft, s. u.) | – | – | | |
| C8 | Server-Neustart während einer **laufenden Aufnahme** | Uploads stauen sich kurz, laufen danach weiter, kein Loch | | | | |

**D. Qualitätsreview** (3 echte Protokolle, mit Fachanwender)

| # | Meeting (Art, Länge, Sprecher) | Halluzinationen (Aussage ohne Beleg) | Fehlende Beschlüsse/Aufgaben | Falsche Zuordnung (Owner/Termin) | Brauchbar? (ja/nein) | Bemerkung |
|---|---|---|---|---|---|---|
| D1 | | | | | | |
| D2 | | | | | | |
| D3 | | | | | | |

Bitte die Protokolle (JSON aus `GET /api/meetings/{id}/summary` oder PDF) und wenn möglich das Transkript mitliefern, damit Prompt-Änderungen begründet werden können.

**Wichtig bei B7 und D:** Transkript auf **fehlenden Text** prüfen, nicht nur auf Lücken in den Zeitstempeln. Ein Segment, das viele Minuten überspannt und nur einen Satz enthält, ist verlorener Text (siehe unten).

### Automatisiert geprüft (Agent, 2026-11-05)

Aufbau: Produktions-Image (`docker build`), Container mit `AUTH_MODE=dev`, echtes WLK (`mai.manner.local:9020`) und echtes LLM (`mai01`, Qwen3.8-27B). Testaudio: das 92-min-Fixture `meeting_1h_de.json` per Windows-TTS (Hedda, Tonhöhe je Sprecher, 500 ms Pausen) vertont = 151 min, plus die ersten 30 min noch einmal → **3:01 h** WebM/Opus 32 kbit/s (33,6 MB). Treiber: Upload über die API, Status alle 5 s, `docker stats` mitgeschrieben.

| Szenario | Ergebnis |
|---|---|
| **Server-Neustart während `transcribing`** (`docker kill` 60 s nach Start, `docker start`) | ✅ Beim Start „Recovered 1 interrupted job(s)“, Job wieder `queued` (ohne Backoff), Transkription von vorn, Meeting endet `done`, Audio unverändert. Zusätzlich grün: `test_worker_kill.py` (harter Kill eines echten uvicorn-Prozesses) und die Worker-/WLK-Tests (29 Tests). |
| **WLK nicht erreichbar → Retry → Erfolg** (WLK-URL auf geschlossenen Port, nach dem ersten Fehler TCP-Weiterleitung zum echten WLK gestartet) | ✅ Versuch 1 `Connection refused` → „Neuer Versuch in 60 s“ → Versuch 2 lieferte 3× leeres Transkript (s. u.) → „Neuer Versuch in 120 s“ → Versuch 3 erfolgreich → `done`. |
| **Langlauf 3:01 h** | Transkription **45:14 min** (4× Echtzeit, wie ausgelegt), Sprecher-Vorschläge 4:08 min, Protokoll: mit Default-Konfiguration **fehlgeschlagen** (s. u.), nach Korrektur per „Erneut versuchen“ 43 s. Container-RAM **226–251 MiB**, flach über die ganze Laufzeit (kein Leck); CPU im Mittel 12 % (ffmpeg-Spitzen bis 213 %), während des Protokolls ~0 % (wartet aufs LLM). `/data` danach 35 MB. |
| **Protokoll-Dauer 3 h** (ohne WLK: Fixture verdoppelt, 2004 Segmente, ~68k Tokens, direkt `summarize.build`) | 32768/4096, Thinking aus: 5 Abschnitte + Reduce in **373 s**, Ergebnis vollständig. Thinking an: scheitert am ersten Abschnitt. 65536/4096, Thinking aus: Map-Antwort **abgeschnitten** → scheitert. |

**Befunde**

1. **Thinking frisst die Ausgabe (behoben per Default).** Ohne `LLM_EXTRA_BODY` denkt Qwen3 und verbraucht die 4096 Ausgabe-Tokens; die Antwort ist leer → „Das Protokoll konnte nicht erstellt werden“. Reproduziert beim 3-h-Fixture und beim echten 3-h-Lauf (sogar mit nur 52 Segmenten, Single-Pass). Das 10-min-Meeting lief zufällig durch. **Änderung:** `.env.example` setzt jetzt `LLM_EXTRA_BODY={"chat_template_kwargs": {"enable_thinking": false}}` (passend zum dort eingetragenen Modell; der Code bleibt anbieterneutral), architecture.md §12 ergänzt. **Die produktive `.env` muss das ebenfalls bekommen.**
2. **Neue Defaults `LLM_CONTEXT_TOKENS=65536`, `LLM_MAX_OUTPUT_TOKENS=8192`, `LLM_TIMEOUT_SECONDS=900`** (`config.py`, `.env.example`, §12). 4096 ist kein Limit des Modells (vLLM meldet `max_model_len` 262144), sondern unser `max_tokens`. 65536/4096 scheiterte, weil die doppelt so großen Map-Abschnitte mehr Einträge liefern, als in 4096 Tokens passen. 65536/8192 hält das Verhältnis von 32768/4096, das funktionierte (~8:1), und halbiert die Zahl der Abschnitte. Erwarteter Nutzen: weniger Doppelungen im Reduce (36 Aufgaben beim 3-h-Lauf). Timeout: gemessen 35–120 s pro Abschnitt bei 4096; bei doppelter Ausgabe ~70–240 s, 900 s lässt Luft bei geteiltem GPU-Server. **Auf Wunsch nicht mit dem echten LLM nachgemessen**, das passiert mit den Feldtests.
3. **WLK verlor Text, ohne dass wir es merkten (behoben).** Der gemeinsam genutzte WLK-Server lieferte für dieselbe Datei mal 4, mal 1, mal 0 Segmente (WAV wie WebM, 1×, 2× und 4× Einspeisetempo, `auto` wie `de`; der Batch-Endpunkt genauso: 0, 0, 2). In WLKs Meldungen steht dann `remaining_time_transcription_policy` ≈ gesamte Audiolänge: Das Audio wurde verarbeitet, aber nie freigegeben („committed“), und am Ende verwirft WLK diese Tokens. Folgen in unseren Läufen:
   - 3-h-Lauf: 52 Segmente, Zeitstempel lückenlos von 0:00 bis 2:54 h, aber nur **4.650 von ~73.000 Zeichen (≈ 6 %)**. Segment 2 reicht von 2:19 min bis 2:25:55 h und enthält einen Satz. Die Plausibilitätsprüfung (`_suspicious`: Ende des letzten Segments ≥ 50 % der Dauer) hat das als gültig akzeptiert, das Protokoll beschreibt nur Anfang und Ende des Meetings.
   - Neustart-Szenario: akzeptiertes Transkript deckt nur 3:32–8:01 min von 10 min ab.
   - Die Neu-Anforderungen (`SUSPECT_RERUNS`) laufen direkt hintereinander, oft innerhalb von Sekunden. In einer schlechten Phase des Servers scheitern dann alle drei.
   Ob echte Aufnahmen genauso betroffen sind (TTS ist monoton, eine Stimme), zeigt erst der Feldtest. Der Fehler liegt im WLK-Server, nicht im Client.
   **Ursache (Server-Log auf `mai`, per SSH geprüft):** ~22.000 × `CUDA failed with error out of memory` im faster-whisper-Encoder, alle im Zeitfenster der Testläufe. Der Server lief mit dem WLK-Default `--backend-policy simulstreaming`: Das Modell liegt dort **doppelt** im GPU-Speicher (faster-whisper als Encoder plus das PyTorch-Modell für WLKs eigenen Decoder, Beam 5), WLK belegte 4,3 GB, dazu 2 GB eines anderen Dienstes (`pyInvoice2Data`) auf der 10-GB-RTX-3080. WLK fängt den OOM pro Schritt ab, liefert dafür keinen Text und schiebt das Audio trotzdem aus dem Fenster. Daher der zufällige Verlust (auch im Batch-Endpunkt). Der vermutete Upstream-Bug #467 war es nicht: Der Klon (`13ee851`, Image vom 3.11.) enthält den Fix bereits.
   **Behoben:** In `/root/code/WhisperLiveKit/compose.mai.yml` (Backup `compose.mai.yml.bak-*` daneben) `--backend-policy localagreement` ergänzt und `--log-level DEBUG` → `INFO` (DEBUG schrieb jedes Token, also Gesprächsinhalte, ins Log), Container neu erstellt. Ergebnis: WLK 2,2 statt 4,3 GB, GPU-Spitze des Rechners 5,0 von 10 GB, **0 OOM**. Dieselbe 3-min-Datei 6× gestreamt: jedes Mal voller Text (1.208–1.242 Zeichen; vorher 0–4 Segmente, meist leer). Batch-Endpunkt 3× identisch (1.214 Zeichen). Der erste 3-h-Lauf danach brach nach ~1 h mit `1011 keepalive ping timeout` ab (3 Versuche): WLK schafft mit LocalAgreement ~4,7× Echtzeit (RTF 0,21), Murmur speiste bis 4× ein, der Rückstand wuchs auf 40–55 s, bis WLK hängen blieb. **Client-Fix:** `wlk.py` bremst jetzt zusätzlich nach `remaining_time_transcription_processing` (gibt es seit dem aktuellen WLK; im backend05-Spike meldete WLK keinen brauchbaren Rückstand). Murmur passt sich damit jeder Server-Leistung an, eine stärkere GPU macht es nur schneller.
   **3-h-Lauf, final (korrigierter Server + Client):** `done` im ersten Versuch nach **46:55 min** (Transkription 45:26, Sprecher 13 s, Protokoll 69 s mit 65536/8192). Transkript **75.073 Zeichen bei ~73.000 erwarteten (≈ 100 %, vorher 6 %)**, gleichmäßig über die Stunden (26.353 / 25.327 / 22.950 Zeichen), kein Segment als „stalled“ erkannt, 0 OOM, 0 Keepalive-Abbrüche, GPU-Spitze 5,5 von 10 GB, `app`-Container 222–281 MiB / CPU im Mittel 12 %. Protokoll: 7 Themen, 5 Beschlüsse, 10 Aufgaben (vorher 36), 4 offene Punkte, 3 nächste Schritte; die Revision „Testumgebung 28. November“ ist korrekt übernommen. Nur 2 Sprecher erkannt, weil die TTS alle vier Rollen mit derselben Stimme spricht; Owner-Labels sind daher hier nicht aussagekräftig. WLK meldete 14× „No ASR output … Resetting buffer“, ohne messbaren Textverlust.
   **Repo-Seite:** `worker._suspicious` erkennt jetzt beide beobachteten Verlustmuster: Die Segmente decken < 50 % der Dauer ab, oder ein Segment ≥ 120 s enthält < 1 Zeichen/s. Bisher zählte nur das Ende des letzten Segments. Beide Fälle sind als Tests hinterlegt (`test_wlk.py`). Neue Anleitung `docs/whisperlivekit.md` (mit asr05 durch [asr.md](asr.md) ersetzt) (Konfiguration, Prüfen, Aktualisieren, Fehlersuche, mehr als 4 Sprecher per diart). Das WLK-Profil in `compose.yaml` war so nicht startfähig: `--diarization` braucht das Extra `diarization-sortformer`. Es nutzt jetzt dieselben Optionen wie der Server. Eintrag in architecture.md §14.
4. **Wiederholversuche bei WLK-Ausfall sind kurz.** `JOB_MAX_ATTEMPTS=3` mit 60 s/120 s Backoff überbrückt nur ~3 min Ausfall, danach `failed` (Audio bleibt erhalten, „Erneut versuchen“ geht). Vorschlag nach den Feldergebnissen: 5 Versuche (60/120/240/480 s ≈ 15 min).
5. Der Speicher des `app`-Containers hängt nicht von der Meetinglänge ab (Streaming über ffmpeg-Pipe). Ein eigenes Speicherlimit ist für v1.0 nicht nötig.

Messdaten (CSV, Protokolle) liegen nur im Scratchpad der Agent-Session und nicht im Repo. `ruff` und `pytest` sind grün (209 Tests). `test_live.py::test_snapshot_is_replayed_to_a_new_sse_client` lief einmal unter Last (parallel zum WLK-Langlauf) in einen Timeout; allein dreimal und im zweiten Gesamtlauf grün.

---

## integration04 – Hardening & Release v1.0

**Status:** ✅
**Ziel:** Produktivsetzung.

- [x] Security-Review:
  - Ownership auf allen Routen
  - Cookie-Flags
  - CSP/Security-Header (Caddy)
  - Größenlimits
  - LDAP-Escaping
  - keine Secrets in Logs/Images
  - Dependency-Audit (`uv`, `npm audit`)
- [x] Empfehlung LDAPS umgesetzt oder bewusst dokumentiert
- [x] Backup/Restore einmal real durchgespielt und dokumentiert
- [x] Docs final: README, architecture.md (Entscheidungs-Log vollständig), `CHANGELOG.md` mit v1.0.0
- [x] Git-Tag `v1.0.0` (erst nach Freigabe durch den Nutzer)

**Akzeptanz:** Review ohne offene kritische Punkte; Tag gesetzt; Vision-Kriterien „v1.0“ aus [vision.md](vision.md) erfüllt.

**Notizen:**

Gestartet, obwohl integration03 noch 🟨 ist (Gerätematrix, Langzeitaufnahme am Gerät, Störfälle am Gerät, Qualitätsreview mit Fachanwender). Der Nutzer hat das so entschieden. Die davon abhängigen v1.0-Kriterien sind unten als offen markiert.

### Security-Review

Statisches Review (Agent `security-reviewer`) plus eigene Prüfungen am laufenden Produktions-Stack. **Keine CRITICAL-Punkte.**

| Bereich | Ergebnis |
|---|---|
| Ownership | ✅ Alle 16 Routen mit `{meeting_id}` laufen über `OwnedMeeting`; fremd/unbekannt = 404; Liste filtert nach `owner_id`; Token-Widerruf nur eigene. `test_ownership_matrix.py` prüft jede Route mit Cookie **und** Token und schlägt fehl, sobald eine Route aus OpenAPI in der Matrix fehlt. Einziger Auth-Weg: `current_user` (Bearer oder Cookie). Ohne Login: nur `login`, `logout`, `config`, `health`, `/docs`, `/openapi.json`, SPA. SSE pro Meeting-ID hinter `OwnedMeeting`. |
| Cookie/JWT | ✅ HttpOnly, SameSite=Lax, HS256 mit festem Algorithmus, `exp`/`sub`/`iss` Pflicht, `SESSION_SECRET` ≥ 32 Zeichen, keine zustandsändernden GETs. **Behoben (MEDIUM):** `Secure` hing am Host-Header (ein Client mit `Host: localhost` bekam ein Cookie ohne `Secure`); jetzt immer `Secure`, nur `AUTH_MODE=dev` auf localhost nicht. Test ergänzt. |
| Security-Header/CSP | **Behoben:** Caddy setzte keine Header. Jetzt HSTS, CSP (`default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'` …, `frame-ancestors 'none'`), `nosniff`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy` (`microphone=(self)`), COOP, `Server` entfernt. `/docs` ohne CSP (Swagger lädt vom CDN). Im Stack geprüft: per `curl -I` alle Header da; per Playwright (Chromium, 390 px) Login, Meeting-Detail, Audio abspielen, Fonts und eine 10-s-Live-Aufnahme mit Fake-Mikrofon **ohne eine CSP-Verletzung**. |
| Größenlimits | ✅ `MAX_UPLOAD_MB` wird beim Streamen geprüft (kein `request.body()`), Pfade aus UUID/int. **Behoben (LOW):** Das 1-MB-Limit nahm jeden PUT aus, also auch `PUT /speakers`, und vertraute auf `Content-Length` (chunked umging es). Jetzt nur der Chunk-PUT ausgenommen (App und Caddy per Pfad-Regex), Anfragen ohne `Content-Length` → 413. Zwei Tests ergänzt; im Stack: 1,1 MB auf `/auth/login` und `PUT /speakers` → 413. |
| LDAP | ✅ `escape_filter_chars` für Benutzername, Gruppe und Verzeichnissuche; Search-then-Bind mit gefundener DN; leeres Passwort abgewiesen (kein anonymer Bind); deaktivierte Konten abgelehnt; TLS mit `CERT_REQUIRED`. |
| LDAPS | **Bewusst dokumentiert:** Der DC `192.168.136.2` lehnt LDAPS ab (636: Verbindung zurückgesetzt) und StartTLS (`unavailable`), es fehlt ein DC-Zertifikat. Murmur kann beides (`LDAP_USE_TLS=true`). Neu: Warnung beim Start, solange TLS aus ist. Eintrag in architecture.md §14. **Aufgabe für die IT:** DC-Zertifikat ausrollen, dann `LDAP_SERVER_PORT=636`, `LDAP_USE_TLS=true`. |
| Secrets | ✅ Keine Passwörter, Tokens oder Authorization-Header in Logs; Tokens nur als SHA-256. Repo und gesamte Git-Historie: keine `.env`, Schlüssel oder Passwörter. Image: läuft als uid 10001, `find` im Container findet keine `.env`/Schlüssel (nur das CA-Bundle des Systems), `docker history` ohne Secrets (`.env` per `.dockerignore` ausgeschlossen, kommt per `env_file`). |
| Templates/Subprozesse/SSRF | ✅ Jinja-Autoescape ohne `safe`-Filter; ffmpeg nur per `create_subprocess_exec`; keine nutzergesteuerten URLs. |
| `uv` (pip-audit) | ⚠️ `filelock 3.32.7` (13 CVEs, Fix ab 4.0.9/4.2.1). **Nicht behebbar:** `litellm 1.108.0` (neueste Version) verlangt `filelock<4`. Wird nur indirekt über `huggingface-hub` für den Tokenizer-Cache benutzt: lokale Dateisperren im Container, keine Angriffsfläche von außen. Bei neuem litellm erneut prüfen. Sonst keine Funde. |
| `npm audit` | ✅ Produktion: **0** (`--omit=dev`). 6 Funde (2 low, 4 moderate) nur im Build-Tooling (`vite-plugin-pwa` → `workbox-build` → `glob`/`minimatch`/`deepmerge`), laufen nie im Browser; der Fix wäre ein Downgrade von `vite-plugin-pwa` (breaking). |

**Bewusst offen (begründet):**

- MEDIUM: Logout löscht nur das Cookie, das JWT bleibt bis `exp` (720 h) gültig. Ein serverseitiger Widerruf bräuchte eine Sitzungstabelle oder eine `session_epoch`-Spalte samt Migration. Das Cookie ist HttpOnly und Secure; ausgeschiedene Nutzer verlieren den Zugriff ohnehin binnen 24 h über den AD-Abgleich. Upgrade-Pfad: `session_epoch` am Nutzer, Logout erhöht ihn.
- LOW: Die Login-Bremse gilt pro Benutzername (5 Fehlversuche → 5 min), nicht pro IP. Ein Angreifer im LAN kann damit einzelne Konten kurz sperren. Die AD-eigene Sperrrichtlinie greift zusätzlich.
- LOW: Das Upload-Budget wird pro Part gesperrt. Parallele Uploads in mehrere Parts desselben Meetings könnten `MAX_UPLOAD_MB` mehrfach ausschöpfen; die PWA lädt nie parallel in mehrere Parts.
- LOW: Im Dev-Modus verrät die Antwortzeit, welche Dev-Nutzer es gibt. Dev ist nicht für Produktion gedacht, der Start warnt laut.

### Backup & Restore (real, 2026-11-05)

Produktions-Image im eigenen Compose-Projekt (`-p murmurv1`, Kopie außerhalb des Repos, `AUTH_MODE=dev`, echtes WLK und LLM), alles über HTTPS (Caddy):

1. Token angelegt, `tts_meeting.ogg` per `scripts/upload.sh` → `done`. PDF und Audio heruntergeladen, SHA-256 des Transkripts notiert.
2. `COMPOSE_FILES="-p murmurv1" scripts/backup.sh` im laufenden Betrieb → Tar mit 212 KB: `murmur.db`, `audio/<id>/part-000.ogg`, `pdf/<id>-v1-….pdf`, alle Dateien gehören `murmur`.
3. **Totalverlust simuliert:** `docker compose down -v` (alle Volumes inkl. Caddy-CA gelöscht).
4. `scripts/restore.sh <tar>` (neu) legt das Volume an, entpackt als uid 10001 und startet `app`, danach `docker compose up -d`.
5. Ergebnis: Meeting `done` in der Liste, Transkript-Hash identisch, **Audio und PDF byteidentisch**, der alte API-Token funktioniert weiter, Migrationen liefen ohne Fehler, `health?deep=1` ok.

Erkenntnis: Ohne Skript ist der Restore fehleranfällig. Eine alte `murmur.db-wal` würde auf die zurückgespielte Datenbank angewendet, und ein Entpacken als root hinterlässt Dateien, die der App nicht gehören. `restore.sh` deckt beides ab. Die Anleitung steht im README unter „Betrieb“.

### v1.0-Kriterien aus vision.md

| Kriterium | Status | Nachweis |
|---|---|---|
| Live-Aufnahme ≥ 4 h auf iOS und Android ohne Datenverlust bei Netzabbrüchen | ⚠️ **offen (integration03)** | Technisch belegt: verlustfreier Recorder mit IndexedDB-Puffer und Wiederaufnahme (frontend05; E2E `resume.spec.ts`: Reload mitten in der Aufnahme → Teil 0 + Teil 1 auf dem Server, Dauer stimmt); serverseitig 3:01 h ohne Textverlust, RAM flach (integration03); heute 10 s Live-Aufnahme im Produktions-Stack unter CSP. **Fehlt:** echte ≥ 4-h-Aufnahme am iPhone und am Android-Gerät inkl. Störfälle. |
| Upload bis 2 GB, wiederaufnehmbar | ✅ | `GET /config` → `max_upload_mb: 2048`. Real über HTTPS: 200 MB in 5-MB-Slices, nach 17 Chunks abgebrochen; Server meldet `next_seq: 17`, doppelter Chunk 15 → 200 (idempotent), Lücke (30) → 409 mit `next_seq: 17`, ab 17 fortgesetzt → 209.715.200 Bytes exakt. Limit: `test_size_limit_is_413_and_leaves_no_partial_data`; UI: `file-upload.test.ts`, E2E-Upload in `core.spec.ts`. |
| Transkript mit Sprechertrennung, umbenennbar, Namensvorschläge | ✅ | WLK mit Sortformer (integration03: 3-h-Lauf mit Sprechern); `test_suggestions_are_stored_and_unknown_labels_ignored`; frontend07 im Browser geprüft (Umbenennen wirkt sofort); E2E `core.spec.ts` (Umbenennen). |
| Strukturiertes Protokoll mit Quellenverweisen | ✅ | Heute im Stack: Protokoll mit Themen, Beschluss, Aufgaben, offenem Punkt und nächsten Schritten, jeweils mit `refs`; `test_entries_without_valid_refs_are_dropped_and_counted`; frontend08: alle 29 Beleg-Chips markieren das richtige Segment. |
| PDF-Export und optionaler Mailversand | ✅ | Heute: `summary.pdf` → 200 und nach Restore byteidentisch; `test_pdf_is_rendered_cached_and_follows_speaker_renames`, `test_send_mail_to_owner_with_pdf_attached`, `test_email_job_sends_mail` (aiosmtpd). Echter SMTP-Versand gehört zur Gerätematrix A11 (integration03). |
| Übersicht inkl. Suche und Status | ✅ | `test_list_search_matches_title_substring_and_treats_wildcards_literally`, `meetings.test.ts`; frontend04 im Browser; heute Liste mit Status `done` nach Restore. |
| Automatische Löschung von Audio nach Frist | ✅ | `test_retention_deletes_only_old_finished_audio`, `test_retention_zero_keeps_everything`, `test_audio_after_retention_is_…` (410); `GET /config` → `audio_retention_days: 30`. |
| Docker-Compose-Stack mit HTTPS | ✅ | Heute aus dem Arbeitsstand gebaut: `docker compose up --build` → `app` healthy (uid 10001), Caddy mit interner CA auf 443, alle Abläufe oben über HTTPS. |

### Prüfungen

- Backend: `ruff check` und `ruff format --check` sauber, `pytest` 213 passed, 2 skipped.
- Frontend: `lint` (5 Warnungen, schon vorher vorhanden), `typecheck`, `test` (70/70) und `build` grün.
- Version: `backend/pyproject.toml` und `frontend/package.json` stehen auf 1.0.0 (OpenAPI meldete schon `1.0.0`).
