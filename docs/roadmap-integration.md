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

**Status:** ⬜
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

**Notizen:** –

---

## integration04 – Hardening & Release v1.0

**Status:** ⬜
**Ziel:** Produktivsetzung.

- [ ] Security-Review:
  - Ownership auf allen Routen
  - Cookie-Flags
  - CSP/Security-Header (Caddy)
  - Größenlimits
  - LDAP-Escaping
  - keine Secrets in Logs/Images
  - Dependency-Audit (`uv`, `npm audit`)
- [ ] Empfehlung LDAPS umgesetzt oder bewusst dokumentiert
- [ ] Backup/Restore einmal real durchgespielt und dokumentiert
- [ ] Docs final: README, architecture.md (Entscheidungs-Log vollständig), `CHANGELOG.md` mit v1.0.0
- [ ] Git-Tag `v1.0.0`

**Akzeptanz:** Review ohne offene kritische Punkte; Tag gesetzt; Vision-Kriterien „v1.0“ aus [vision.md](vision.md) erfüllt.

**Notizen:** –
