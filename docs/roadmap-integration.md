# Roadmap Integration

Start erst, wenn **frontend09** ✅ ist. Pro Session **genau eine Phase**. Nach Abschluss die Checkboxen abhaken, `Status` auf ✅ setzen und Abweichungen unter „Notizen“ festhalten.

Status-Legende: ⬜ offen · 🟨 in Arbeit · ✅ fertig

---

## integration01 – Full-Stack-Docker & HTTPS

**Status:** ⬜
**Ziel:** Der Drei-Befehle-Betrieb funktioniert auf einem frischen Host.

- [ ] Ein Image (`Dockerfile` Root), das Frontend-Build und Backend enthält; `compose.yaml` mit `app` + `caddy`; Profil `asr` (WLK aus `external/WhisperLiveKit`, GPU) getestet oder dokumentiert
- [ ] Caddy: `tls internal` (Root-CA-Export und Installation auf iOS/Android im README beschrieben) und eigenes Zertifikat via `CADDY_TLS`
- [ ] `compose.dev.yaml` startet Backend (Reload) + Frontend (HMR) zusammen
- [ ] `scripts/smoke.sh`: Login (Dev-User) → Upload `sample_speech.wav` → wartet auf `done` → prüft Summary und PDF
- [ ] README-Abschnitte Quickstart/Docker gegen die Realität geprüft und korrigiert

**Akzeptanz:** Auf einer frischen VM: `git clone --recurse-submodules`, `cp .env.example .env`, `.env` anpassen, `docker compose up --build`. Danach läuft `scripts/smoke.sh` grün, und die App ist per Handy über HTTPS nutzbar.

**Notizen:** –

---

## integration02 – End-to-End-Tests

**Status:** ⬜
**Ziel:** Automatisierte Absicherung der Kern-Flows.

- [ ] Playwright in `e2e/` (Chromium, Mobile-Viewport), läuft gegen den Dev-Stack mit `AUTH_MODE=dev`
- [ ] Fake-Mikrofon: `--use-fake-device-for-media-stream --use-file-for-fake-audio-capture=sample_speech.wav`
- [ ] Szenarien:
  - Login
  - Aufnahme 60 s → Stopp → Status bis `done` → Protokoll sichtbar
  - Upload
  - Sprecher umbenennen → Name im Protokoll
  - PDF-Download
  - Löschen
- [ ] Sicherheits-Szenario: User B öffnet die URL eines Meetings von User A → „nicht gefunden“
- [ ] Headless-Client-Szenario: Token in der UI anlegen → `scripts/upload.sh` lädt eine Datei hoch → Meeting erscheint in der PWA des Token-Besitzers → Token widerrufen → Skript bekommt 401
- [ ] Wiederaufnahme-Szenario: Reload während der Aufnahme → Fortsetzen-Dialog → vollständiges Audio
- [ ] Ziel `npm run e2e` (bzw. Task in VS Code), Doku im README

**Akzeptanz:** Alle Szenarien laufen lokal reproduzierbar grün (gegen echte WLK/LLM im Firmennetz oder mit `fake_wlk` + LLM-Mock-Konfiguration).

**Notizen:** –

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
