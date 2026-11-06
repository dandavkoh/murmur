# Murmur

**Meetings aufnehmen. Protokoll bekommen.**
Murmur ist eine mobile Web-App (PWA). Sie nimmt Termine auf oder nimmt Audiodateien entgegen, transkribiert sie im eigenen Netz, erkennt Sprecher und erstellt daraus ein **faktentreues, strukturiertes Protokoll**, auf Wunsch als PDF per Mail.

> Status: **v1.0.0**. Änderungen: [CHANGELOG.md](CHANGELOG.md) · Fortschritt: [Roadmaps](#roadmap--arbeiten-mit-ki-agenten).

---

## Features

- 🎙️ **Live-Aufnahme am Smartphone**: großer Aufnahme-Button, Pegelanzeige, Timer, Live-Transkript
- 🛟 **Verlustfrei**: Audio wird lokal gepuffert und in Abschnitten hochgeladen. Netzabbrüche, Reloads und mehrstündige Termine kosten keine Daten.
- 📁 **Datei-Upload**: vorhandene Aufnahmen (Diktiergerät, Teams-Export …) einreichen, auch große Dateien, wiederaufnehmbar
- ⏳ **Läuft im Hintergrund weiter**: App schließen, später Status ansehen
- 🗣️ **Sprechertrennung & Namen**: Sprecher werden erkannt, das LLM schlägt Namen vor, die AD-Suche hilft beim Zuordnen
- 📋 **Strukturiertes Protokoll**:
  - Zusammenfassung
  - Beschlüsse
  - Aufgaben (wer/was/bis wann)
  - offene Punkte
  - nächste Schritte
- 🔎 **Mit Belegen**: Jeder Eintrag verweist auf die Transkriptstelle (antippen springt hin und spielt das Audio ab). Unbelegtes fliegt raus.
- 📄 **PDF & Mail**: schön gestaltetes PDF, optional automatisch nach dem Meeting per Mail
- 🔐 **Windows-Login (AD/LDAP)**: Jeder sieht ausschließlich seine eigenen Meetings.
- 🏠 **On-Prem**: Transkription (WhisperLiveKit) und LLM laufen im Firmennetz. Externe LLM-APIs (OpenAI, Anthropic, OpenRouter …) sind per Konfiguration möglich.
- 🔌 **Offene API**: Andere Tools und Geräte nutzen dieselbe REST-API wie die App, per persönlichem API-Token (z. B. Raspberry Pi mit Raummikrofon, Sync-Skripte). Mehr dazu unter [API für andere Tools](#api-für-andere-tools).
- 🧹 **Aufbewahrung**: Audiodateien werden nach X Tagen automatisch gelöscht, Protokolle bleiben.
- 🐳 **Einfacher Betrieb**: ein `docker compose up`

Mehr zum Warum: [docs/vision.md](docs/vision.md) · Technik: [docs/architecture.md](docs/architecture.md)

## Screenshots

**Demo-Video (2 min):** [media/murmur-demo.mp4](media/murmur-demo.mp4), ein Rundgang durch App, Verarbeitung, Faktencheck, PDF und API.

Echte Aufnahmen der App (v1.0, Produktions-Stack). Das Demo-Meeting ist ein gestellter, per Text-to-Speech vertonter Jour fixe mit drei Stimmen. Transkript, Sprechervorschläge und Protokoll kommen unverändert aus WhisperLiveKit und dem LLM.

| Meetings | Aufnahme | Verarbeitung |
|---|---|---|
| <img src="docs/screenshots/meetings.webp" width="250" alt="Meeting-Übersicht mit Suche und Status"> | <img src="docs/screenshots/record.webp" width="250" alt="Live-Aufnahme mit Pegel und Timer"> | <img src="docs/screenshots/processing.webp" width="250" alt="Status-Timeline während der Transkription"> |
| **Protokoll** | **Aufgaben mit Belegen** | **Sprecher-Vorschläge** |
| <img src="docs/screenshots/summary.webp" width="250" alt="Protokoll: Zusammenfassung"> | <img src="docs/screenshots/tasks.webp" width="250" alt="Aufgaben mit Wer, Bis wann und Belegen"> | <img src="docs/screenshots/speakers.webp" width="250" alt="LLM-Namensvorschlag mit Begründung"> |
| **Transkript** | **Dark Mode** | **Protokoll (dunkel)** |
| <img src="docs/screenshots/transcript.webp" width="250" alt="Transkript mit Sprechernamen"> | <img src="docs/screenshots/meetings-dark.webp" width="250" alt="Übersicht im Dark Mode"> | <img src="docs/screenshots/summary-dark.webp" width="250" alt="Protokoll im Dark Mode"> |

**PDF-Protokoll** (Export und Mail-Anhang):

<p>
  <img src="docs/screenshots/pdf-1.webp" width="400" alt="PDF-Protokoll Seite 1: Zusammenfassung, Themen, Beschlüsse">
  <img src="docs/screenshots/pdf-2.webp" width="400" alt="PDF-Protokoll Seite 2: Aufgaben-Tabelle, offene Punkte, nächste Schritte">
</p>

## Wie es funktioniert

```
PWA ──Chunks (HTTPS)──► Backend (FastAPI) ──► /data (Audio, SQLite)
 ▲                         │
 └──── SSE (Status) ───────┤  Job-Pipeline:
                           ├─► WhisperLiveKit  → Transkript + Sprecher
                           ├─► LLM (LiteLLM)   → Sprecher-Namen, Protokoll (Map-Reduce mit Belegen)
                           └─► SMTP            → PDF per Mail
```

---

## Schnellstart (Docker)

> **Ausführliche Server-Anleitung** (eigenes Zertifikat, Caddy oder vorhandener nginx, Smartphones, Backup, Fehlersuche): [docs/deployment.md](docs/deployment.md)

Voraussetzungen: Docker inkl. Compose v2, die Ports 80 und 443 frei, Zugriff auf WhisperLiveKit, den LLM-Server und das AD. `PUBLIC_HOST` muss per DNS auf den Docker-Host zeigen, auch von den Handys aus.

```bash
git clone --recurse-submodules <repo-url> murmur && cd murmur
cp .env.example .env
nano .env            # Pflicht: PUBLIC_HOST, SESSION_SECRET, LDAP_APP_PASSWORD
docker compose up --build
```

`SESSION_SECRET` erzeugen mit `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Unter Windows bricht der Klon ab („Filename too long“, WhisperLiveKit hat ein tief verschachteltes Untermodul); dann mit `git -c core.longpaths=true clone --recurse-submodules …` klonen.

Danach `https://<PUBLIC_HOST>` im Browser öffnen, mit dem Windows-Konto anmelden und auf dem Handy „Zum Home-Bildschirm hinzufügen“. API-Doku: `https://<PUBLIC_HOST>/docs`, Health: `https://<PUBLIC_HOST>/api/health?deep=1`. Aufrufe über `http://` leitet Caddy auf HTTPS um.

**Funktionstest:** `scripts/smoke.sh` meldet sich an, lädt eine kurze Testaufnahme hoch, wartet auf das fertige Protokoll und prüft Zusammenfassung und PDF (Dauer etwa 1–3 Minuten, braucht `curl` und `jq`):

```bash
SMOKE_USER=<konto> SMOKE_PASSWORD=<passwort> MURMUR_URL=https://<PUBLIC_HOST>   MURMUR_CURL_OPTS="--cacert murmur-root.crt" scripts/smoke.sh
```

Das Test-Meeting wird am Ende wieder gelöscht. `murmur-root.crt` kommt aus dem nächsten Abschnitt. Unter Windows (Git Bash) zusätzlich `--ssl-no-revoke` in `MURMUR_CURL_OPTS`.

### HTTPS und Root-Zertifikat

Browser geben das Mikrofon nur über HTTPS frei. Der mitgelieferte Caddy-Proxy erzeugt per Default ein Zertifikat mit eigener CA (`CADDY_TLS=internal`). Damit Handys und Browser ihm vertrauen, die Root-CA einmal exportieren und auf jedem Gerät installieren:

```bash
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt ./murmur-root.crt
```

Die Root-CA (`Caddy Local Authority`, 10 Jahre gültig) liegt im Volume `caddy-data`. Solange das Volume bleibt, bleibt sie gleich. Wird es gelöscht, entsteht eine neue CA, und alle Geräte brauchen die neue Datei.

Die Datei per Mail, AirDrop oder Dateiablage aufs Handy bringen. Dann:

- **iOS / iPadOS:**
  1. Datei in Mail oder Dateien antippen → „Profil geladen“.
  2. *Einstellungen → Allgemein → VPN und Geräteverwaltung →* Profil „Caddy Local Authority“ → *Installieren*.
  3. *Einstellungen → Allgemein → Info → Zertifikatsvertrauenseinstellungen →* „Caddy Local Authority“ **aktivieren**. Ohne diesen Schritt bleibt die Warnung.
- **Android** (Menünamen variieren je nach Hersteller):
  1. *Einstellungen → Sicherheit → Weitere Sicherheitseinstellungen → Verschlüsselung und Anmeldedaten → Zertifikat installieren → CA-Zertifikat*.
  2. Warnung bestätigen und `murmur-root.crt` auswählen.
  3. Chrome neu starten. Firefox nutzt eigene Zertifikate: dort unter *Einstellungen → Über Firefox* fünfmal aufs Logo tippen, dann *Geheime Einstellungen → Zertifikate von Drittanbietern verwenden* einschalten.
- **Windows / macOS** (Desktop-Browser): unter Windows Doppelklick → *Zertifikat installieren → Lokaler Computer → Vertrauenswürdige Stammzertifizierungsstellen*. Unter macOS in die Schlüsselbundverwaltung ziehen und auf *Immer vertrauen* stellen.

Alternativ ein Firmenzertifikat nutzen: `cert.pem` (inkl. Zwischenzertifikate) und `key.pem` nach `./certs/` legen und `CADDY_TLS=/certs/cert.pem /certs/key.pem` setzen. Dann entfällt die Installation auf den Geräten, sofern sie der Firmen-CA schon vertrauen.

### WhisperLiveKit selbst mitstarten

Ausführliche Anleitung für einen eigenen WLK-Server (Version, Optionen, Prüfen, Fehlersuche): [docs/whisperlivekit.md](docs/whisperlivekit.md). **WLK muss mit `--backend-policy localagreement` laufen.** Mit dem Default `simulstreaming` lief die GPU voll und Text ging stillschweigend verloren (integration03).

Nur nötig, wenn kein separater WLK-Server läuft. Braucht eine NVIDIA-GPU mit dem NVIDIA Container Toolkit. In `.env` `WLK_BASE_URL=http://whisperlivekit:8000` setzen, dann:

```bash
docker compose --profile asr up --build
```

Das Profil baut WhisperLiveKit aus dem Submodul (`git submodule update --init --recursive`), startet es mit faster-whisper, LocalAgreement, `medium`, Sortformer-Diarisierung und `--log-level INFO` und legt die Modelle im Volume `hf-cache` ab.

### Konfiguration

Alle Einstellungen stehen kommentiert in [`.env.example`](.env.example). Vollständige Referenz: [architecture.md §12](docs/architecture.md#12-konfiguration-env). Die wichtigsten:

| Bereich | Variablen |
|---|---|
| App | `PUBLIC_HOST`, `SESSION_SECRET`, `CADDY_TLS` |
| Login (AD) | `LDAP_SERVER_HOST`, `LDAP_APP_DN`, `LDAP_APP_PASSWORD`, `LDAP_SEARCH_BASE`, optional `LDAP_REQUIRED_GROUP` |
| Transkription | `WLK_BASE_URL` |
| LLM | `LLM_MODEL`, `LLM_API_BASE`, `LLM_API_KEY`, `LLM_CONTEXT_TOKENS` |
| Mail (optional) | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` |
| Aufbewahrung | `AUDIO_RETENTION_DAYS` |

**LLM wechseln:** Es ist nur `.env` anzupassen, Code bleibt unverändert. Beispiele (LiteLLM-Modellstrings):

```dotenv
# Eigener OpenAI-kompatibler Server (Default)
LLM_MODEL=openai/nvidia/Qwen3.8-27B-NVFP4
LLM_API_BASE=http://mai01.manner.local:8000/v1
# OpenRouter
LLM_MODEL=openrouter/<anbieter>/<modell>
LLM_API_KEY=sk-or-...
# Anthropic / OpenAI direkt
LLM_MODEL=anthropic/<modell>        # bzw. openai/<modell>
LLM_API_KEY=...
```

### Betrieb

- **Daten** liegen im Volume `murmur-data` (`/data`): `murmur.db`, `audio/` und `pdf/` (PDF-Cache). Der Container läuft als unprivilegierter Nutzer (uid 10001).
- **Backup**: `scripts/backup.sh [Zielordner]` schreibt ein Tar mit konsistentem SQLite-Snapshot (`.backup`, läuft im laufenden Betrieb), `audio/` und `pdf/` (Default `./backups`). Regelmäßig per Cron ausführen und das Tar außerhalb des Servers ablegen; es enthält vertrauliche Meeting-Inhalte.
- **Restore**: `scripts/restore.sh backups/murmur-<datum>.tar` stoppt `app`, **ersetzt** Datenbank, Audio und PDF-Cache im Volume und startet `app` wieder. Auf einem neuen Host: Repo klonen, `.env` (mit demselben `SESSION_SECRET`) anlegen, `scripts/restore.sh <tar>`, dann `docker compose up -d`. API-Tokens bleiben gültig. Andere Compose-Dateien bzw. Projektname: `COMPOSE_FILES="-p name"` bzw. `COMPOSE_FILES="-f compose.yaml -f compose.dev.yaml"`.
- **Sicherheit**: Caddy setzt HSTS, CSP und weitere Security-Header. `LDAP_USE_TLS=true` (LDAPS 636 oder StartTLS) verwenden, sobald der DC ein Zertifikat hat, sonst gehen AD-Passwörter im Klartext durchs LAN (Warnung im Log).
- **Aufbewahrung**: Ein stündlicher Task löscht Audiodateien fertiger Meetings nach `AUDIO_RETENTION_DAYS` (Transkript und Protokoll bleiben).
- **Herunterfahren**: Laufende Jobs werden zurückgestellt und beim nächsten Start von vorn fortgesetzt.
- **Update**: `git pull --recurse-submodules && docker compose up --build -d`. Datenbank-Migrationen laufen automatisch.
- **Logs**: `docker compose logs -f app`
- **Health**: `https://<PUBLIC_HOST>/api/health?deep=1`

### API für andere Tools

Die PWA ist nur ein Client. Jedes Tool kann Audio einreichen und Protokolle abholen:

1. In der App unter **Einstellungen → API-Zugänge** ein Token anlegen (z. B. „Besprechungsraum 2“).
2. Das Token im Header `Authorization: Bearer mur_…` mitsenden. Das Tool handelt dann als du: Meetings landen in deiner Übersicht, Mails gehen an dich.
3. Ablauf: `POST /api/meetings` → `PUT …/parts/0/chunks/0` (Datei) → `POST …/finish`. Danach den Status über `GET /api/meetings/{id}` abfragen (oder `…/events` per SSE) und am Ende `GET …/summary` bzw. `…/summary.pdf` abholen.

Interaktive Doku: `https://<PUBLIC_HOST>/docs`. Ausführliche Anleitung (Chunk-Protokoll, SSE, Fehlercodes): [docs/api.md](docs/api.md). Fertiges Beispielskript: [`scripts/upload.sh`](scripts/upload.sh).

---

## Entwicklung

> **Schritt-für-Schritt-Anleitung** (mit und ohne Docker, Live-Reload, VS Code, Smartphone per HTTPS): [docs/development.md](docs/development.md)

### Voraussetzungen

| Tool | Version |
|---|---|
| Python | 3.13 (wird von uv verwaltet) |
| [uv](https://docs.astral.sh/uv/) | aktuell |
| Node.js | 24 LTS |
| ffmpeg | im `PATH` |
| Docker | optional, für Dev-über-Docker |
| WeasyPrint-Systemlibs | nur für PDF lokal (Windows: GTK-Runtime, siehe WeasyPrint-Doku), alternativ Dev über Docker |

```bash
git clone --recurse-submodules <repo-url> murmur && cd murmur
# oder nachträglich:
git submodule update --init
cp .env.example .env
```

Für lokale Entwicklung in `.env`:

```dotenv
AUTH_MODE=dev
DEV_USERS=alice:alice,bob:bob
DATA_DIR=./data
DATABASE_URL=sqlite:///./data/murmur.db
```

`AUTH_MODE=dev` umgeht das AD. Für echten Login einfach `ldap` lassen (Firmennetz nötig).

### Lokal (ohne Docker)

Zwei Terminals:

```bash
cd backend
uv sync
uv run fastapi dev app/main.py        # http://localhost:8000  (API-Doku: /docs)
```

```bash
cd frontend
npm install
npm run dev                           # http://localhost:5173  (proxied /api → :8000)
# Backend auf anderem Port? VITE_API_TARGET=http://localhost:8010 npm run dev
```

**Am Handy testen** (Mikrofon braucht HTTPS):

```bash
cd frontend && VITE_HTTPS=1 npm run dev -- --host
```

Danach `https://<PC-IP>:5173` am Handy öffnen und die Zertifikatswarnung akzeptieren. Handy und PC müssen im selben Netz sein.

### Dev-Zyklus

1. Phase aus der Roadmap wählen (siehe unten).
2. Backend ändern → `uv run pytest` / `uv run ruff check --fix && uv run ruff format`
3. API geändert? → im Frontend `npm run gen:api` (Typen aus OpenAPI neu erzeugen)
4. Frontend ändern → `npm run lint && npm run typecheck && npm test`
5. Gesamtflow im Browser prüfen, auf dem Handy mit `VITE_HTTPS=1`.

### VS Code

Die Repo-Konfiguration liegt in `.vscode/`:

- **Empfohlene Extensions** (`extensions.json`): Python, Ruff, Biome, Tailwind CSS IntelliSense, Container Tools. VS Code schlägt sie beim Öffnen vor.
- **Debugging** (`launch.json`):
  - *Backend: FastAPI*: Uvicorn mit debugpy, Breakpoints im Backend
  - *Frontend: Chrome*: öffnet `localhost:5173` mit Debugger
  - *Full Stack*: beides zusammen
- **Tasks** (`tasks.json`): Backend-Tests, Frontend-Tests, E2E-Tests, Lint, `gen:api`
- **Interpreter**: `backend/.venv` (wird durch `uv sync` angelegt), in `settings.json` vorkonfiguriert.

Workspace öffnen: `code .` im Repo-Root.

### Dev über Docker

Wer lokal kein Python/Node/ffmpeg/WeasyPrint installieren will:

```bash
docker compose -f compose.yaml -f compose.dev.yaml up --build
```

- Backend mit Auto-Reload (`backend/app` gemountet): `http://localhost:8000` direkt, ohne TLS (das Mikrofon geht nur auf `localhost`). Caddy läuft wie in Produktion zusätzlich auf 80/443; `up --build app frontend` lässt ihn weg. Am Handy testen: `VITE_HTTPS=1` voranstellen.
- Daten in `./data`
- Frontend: Vite-Devserver mit HMR auf `http://localhost:5173` (`/api` geht an den `app`-Service)

Tests im Container:

```bash
docker compose -f compose.yaml -f compose.dev.yaml exec app uv run pytest
```

### Tests

| Was | Befehl |
|---|---|
| Backend | `cd backend && uv run pytest` |
| Frontend | `cd frontend && npm test` |
| End-to-End | `cd e2e && npm run e2e` (VS Code: Task *E2E: test*) |

In den Tests werden externe Dienste gefakt (LDAP-Mock, Fake-WhisperLiveKit, LLM-Mock, SMTP-Fake). Für Unit- und Integrationstests ist also kein Firmennetz nötig.

#### End-to-End-Tests (`e2e/`)

Playwright mit Chromium im Mobile-Viewport (Pixel 7) gegen den Dev-Stack: Vite-Devserver plus Backend mit `AUTH_MODE=dev` (Nutzer `alice`, `bob`). Das Mikrofon ist ein Fake-Gerät, das `backend/tests/fixtures/sample_speech.wav` in Schleife abspielt. Playwright startet alles selbst; jeder Lauf beginnt mit leerer Datenbank.

```bash
cd e2e
npm install
npm run e2e:install   # einmalig: Chromium für Playwright
npm run e2e           # ca. 3 Minuten; Bericht: npx playwright show-report
```

- **Szenarien:** Login, Aufnahme 60 s bis zum fertigen Protokoll, Upload, Sprecher umbenennen (Name im Protokoll), PDF, Löschen, User B sieht die Meeting-URL von User A nur als „nicht gefunden“, Headless-Client (Token in der UI anlegen → `scripts/upload.sh` → Meeting in der PWA → Token widerrufen → 401), Reload während der Aufnahme → Fortsetzen → beide Abschnitte vollständig auf dem Server.
- **Kein Firmennetz nötig:** `e2e/stack.py` startet ein Fake-WhisperLiveKit und das Backend; das LLM antwortet über LiteLLMs `mock_response` (per `LLM_EXTRA_PARAMS`) mit einem festen Protokoll.
- **Backend läuft per Default im App-Image (Docker)**, damit das PDF auf jedem Rechner wie in Produktion gerendert wird; die aktuellen Quellen aus `backend/` werden hineingemountet. Der erste Lauf baut das Image. Ohne Docker: `E2E_BACKEND=local npm run e2e` (braucht `uv`, ffmpeg und die WeasyPrint-Libs).
- Ports 8765 (API) und 5180 (Vite), änderbar mit `E2E_API_PORT` / `E2E_WEB_PORT`. Das Headless-Szenario braucht `bash`, `curl` und `jq` (Windows: Git Bash; anderer Pfad per `E2E_BASH`).

### Projektstruktur

```
├─ backend/              FastAPI-App (siehe backend/AGENTS.md)
├─ frontend/             React-PWA (siehe frontend/AGENTS.md)
├─ e2e/                  Playwright-End-to-End-Tests
├─ docs/                 Vision, Architektur, Roadmaps
├─ external/WhisperLiveKit   Git-Submodul (Referenz / optionales Self-Hosting)
├─ Dockerfile            ein Image: Frontend-Build + Backend
├─ compose.yaml          app + caddy (+ Profil asr)
├─ compose.dev.yaml      Dev-Overrides (Reload)
├─ compose.proxy.yaml    Override hinter eigenem Reverse Proxy (ohne Caddy)
├─ deploy/nginx/         nginx-Vorlage für diesen Fall
├─ Caddyfile             HTTPS-Proxy (TLS, SSE, Größenlimit)
├─ scripts/              upload.sh (API-Beispiel), smoke.sh (Funktionstest), backup.sh, restore.sh, seed-meetings.sh
└─ .env.example          Konfigurationsvorlage
```

---

## Roadmap & Arbeiten mit KI-Agenten

Die Umsetzung erfolgt in kleinen, abgeschlossenen Phasen, jeweils eine pro Agent-Session:

| Bereich | Phasen | Dokument |
|---|---|---|
| Backend | `backend01` … `backend10` | [docs/roadmap-backend.md](docs/roadmap-backend.md) |
| Frontend | `frontend01` … `frontend09` | [docs/roadmap-frontend.md](docs/roadmap-frontend.md) |
| Integration | `integration01` … `integration04` | [docs/roadmap-integration.md](docs/roadmap-integration.md) |

Neue Session starten und den passenden Prompt aus [docs/session-prompts.md](docs/session-prompts.md) einfügen, kurz: **„starte phase backend01“**. Der Agent liest [AGENTS.md](AGENTS.md), setzt genau diese Phase um, prüft die Akzeptanzkriterien und hakt sie in der Roadmap ab.

## Troubleshooting

| Problem | Ursache / Lösung |
|---|---|
| Mikrofon-Button tut nichts | Seite nicht über HTTPS (oder `localhost`) geöffnet |
| Meeting endet mit „keine Sprache erkannt“ | Aufnahme enthält keine verständliche Sprache (auch bei reinen Testtönen) |
| iPhone stoppt Aufnahme | iOS pausiert PWAs im Hintergrund oder bei Sperre. Display anlassen und nach Rückkehr „Fortsetzen“ wählen, es geht nichts verloren. |
| Zertifikatswarnung am Handy | Caddy-Root-CA installieren, unter iOS zusätzlich vertrauen (siehe [HTTPS und Root-Zertifikat](#https-und-root-zertifikat)) |
| Login schlägt fehl | `LDAP_*` prüfen; Logs `docker compose logs app`; Testweise `AUTH_MODE=dev` |
| Meeting hängt in „Transkription“ | `/api/health?deep=1` → WhisperLiveKit erreichbar? Jobs werden automatisch wiederholt, sonst „Erneut versuchen“ |
| Zusammenfassung bricht ab | `LLM_CONTEXT_TOKENS` passend zum Modell/Server setzen |
