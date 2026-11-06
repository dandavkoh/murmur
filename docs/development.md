# Entwicklung: lokal starten, entwickeln, am Handy testen

Diese Anleitung bringt Murmur auf deinem Rechner zum Laufen, mit Live-Reload für Server und App, und zeigt, wie du mit dem Smartphone echte Aufnahmen testest. Für den Betrieb auf einem Server siehe [deployment.md](deployment.md).

WhisperLiveKit und das LLM laufen bereits im Firmennetz (`mai`, `mai01`). Lokal startest du nur Murmur selbst.

## 1. Einmalig vorbereiten

```bash
git -c core.longpaths=true clone --recurse-submodules <repo-url> murmur
cd murmur
cp .env.example .env
```

In `.env` ändern:

```dotenv
AUTH_MODE=dev
DEV_USERS=alice:alice,bob:bob
SESSION_SECRET=<Ausgabe von: python -c "import secrets; print(secrets.token_urlsafe(48))">
```

- `AUTH_MODE=dev` umgeht das AD: Anmeldung mit `alice`/`alice`. Mit `AUTH_MODE=ldap` und `LDAP_APP_PASSWORD` geht im Firmennetz auch der echte Windows-Login.
- `WLK_BASE_URL` und `LLM_*` stehen in `.env.example` schon auf den Firmenservern.
- `core.longpaths=true` braucht es nur unter Windows (tief verschachteltes Untermodul in WhisperLiveKit).

Danach entscheidest du dich für **Docker** (Abschnitt 2, nichts außer Docker nötig) oder **ohne Docker** (Abschnitt 3, schnellster Reload, Debugger in VS Code).

## 2. Mit Docker

```bash
docker compose -f compose.yaml -f compose.dev.yaml up --build app frontend
```

| Was | Wo |
|---|---|
| App (Vite mit Hot Reload) | http://localhost:5173 |
| Backend direkt, API-Doku | http://localhost:8000/docs |
| Daten (DB, Audio, PDF) | `./data` |

- **Live-Reload:** `backend/app` und `frontend/` sind in die Container gemountet. Eine gespeicherte Python-Datei startet uvicorn neu, eine gespeicherte Frontend-Datei landet per HMR sofort im Browser. Das Frontend nutzt dafür Polling, weil Dateiereignisse von Windows-Laufwerken nicht im Container ankommen.
- `app frontend` am Ende sorgt dafür, dass Caddy nicht mitstartet (der braucht Port 80/443 und ist für die Entwicklung unnötig).
- Ports frei wählbar in `.env`: `APP_PORT` (Backend, Default 8000) und `WEB_PORT` (App, Default 5173), z. B. `APP_PORT=8077` wenn Portainer 8000 belegt. Das Frontend erreicht das Backend intern immer, die beiden sind unabhängig. Am Handy dann `https://<PC-IP>:<WEB_PORT>`.
- Tests im Container: `docker compose -f compose.yaml -f compose.dev.yaml exec app uv run pytest`
- Neue Python-Abhängigkeit oder `npm`-Paket: einmal `up --build` bzw. den `frontend`-Container neu starten (`npm ci` läuft beim Start).
- Stoppen: `Strg+C`, aufräumen mit `docker compose -f compose.yaml -f compose.dev.yaml down` (die Daten in `./data` bleiben).

**Am Handy testen:** siehe Abschnitt 5, Variante Docker.

## 3. Ohne Docker

Voraussetzungen: [uv](https://docs.astral.sh/uv/), Node.js 24, ffmpeg im `PATH`. Für PDFs zusätzlich die WeasyPrint-Bibliotheken (Windows: GTK-Runtime, siehe WeasyPrint-Doku). Ohne sie läuft alles außer dem PDF.

In `.env` zusätzlich:

```dotenv
DATA_DIR=./data
DATABASE_URL=sqlite:///./data/murmur.db
```

Zwei Terminals:

```bash
cd backend
uv sync
uv run fastapi dev app/main.py     # http://localhost:8000, Reload bei jeder Änderung in backend/app
```

```bash
cd frontend
npm install
npm run dev                        # http://localhost:5173, HMR; /api geht an :8000
```

Läuft das Backend auf einem anderen Port (z. B. weil 8000 belegt ist: `uv run fastapi dev app/main.py --port 8010`), dem Frontend den Port mitgeben:

```bash
VITE_API_TARGET=http://localhost:8010 npm run dev
```

PowerShell: `$env:VITE_API_TARGET="http://localhost:8010"; npm run dev`

## 4. VS Code

`code .` im Repo-Root öffnen. Die Konfiguration liegt in `.vscode/`:

- **Extensions:** VS Code schlägt beim Öffnen die empfohlenen vor (Python, Ruff, Biome, Tailwind, Container Tools). Annehmen.
- **Python-Interpreter:** `backend/.venv` (entsteht durch `uv sync`), ist voreingestellt.
- **Formatieren beim Speichern:** Ruff (Python) und Biome (TypeScript) sind eingerichtet.

**Debuggen** (Ansicht *Ausführen und Debuggen*, `Strg+Shift+D`):

| Konfiguration | Was passiert |
|---|---|
| *Backend: FastAPI* | uvicorn mit Reload unter dem Debugger, Breakpoints in `backend/app` |
| *Backend: pytest* | Tests unter dem Debugger |
| *Frontend: Chrome* | Chrome auf `localhost:5173` mit Breakpoints in `frontend/src` (Vite muss laufen) |
| *Full Stack* | startet Vite als Task, dann Backend und Chrome zusammen. **Der übliche Einstieg.** |

**Tasks** (`Strg+Shift+P` → *Tasks: Run Task*): Dev-Server einzeln, Tests, Lint, `Frontend: gen:api`, `E2E: test`, `Docker: up`.

### Typischer Ablauf

1. *Full Stack* starten (`F5`), im Chrome-Fenster mit `alice`/`alice` anmelden.
2. Backend ändern → speichern → uvicorn lädt neu. Tests: Task *Backend: test*.
3. API geändert (Route, Schema)? → Task *Frontend: gen:api*, damit die TypeScript-Typen passen.
4. Frontend ändern → speichern → Browser aktualisiert sich selbst.
5. Vor dem Commit: `uv run ruff check && uv run ruff format --check && uv run pytest` im Backend, `npm run lint && npm run typecheck && npm test` im Frontend (oder die Tasks).
6. Größere Änderung am Gesamtablauf: `cd e2e && npm run e2e` (Playwright, ca. 3 Minuten, braucht kein Firmennetz).

## 5. Smartphone einbinden

Browser geben das Mikrofon nur über **HTTPS** frei (Ausnahme: `localhost`, das gibt es auf dem Handy nicht). Für die Entwicklung reicht ein selbstsigniertes Zertifikat von Vite.

Voraussetzungen:
- Handy und Rechner im selben Netz (Firmen-WLAN).
- Windows-Firewall lässt Port 5173 eingehend zu (beim ersten Start fragt Windows nach; sonst: *Windows Defender Firewall → Erweiterte Einstellungen → Eingehende Regeln → Neue Regel → Port 5173 TCP*).
- IP des Rechners: `ipconfig` (Windows) bzw. `ip addr` (Linux), z. B. `192.168.10.42`.

**Variante Docker:**

```bash
VITE_HTTPS=1 docker compose -f compose.yaml -f compose.dev.yaml up --build app frontend
```

PowerShell: `$env:VITE_HTTPS="1"; docker compose -f compose.yaml -f compose.dev.yaml up --build app frontend`

**Variante ohne Docker** (Backend wie in Abschnitt 3):

```bash
cd frontend
VITE_HTTPS=1 npm run dev -- --host
```

PowerShell: `$env:VITE_HTTPS="1"; npm run dev -- --host`

**Am Handy:**

1. `https://192.168.10.42:5173` öffnen (deine IP).
2. Zertifikatswarnung bestätigen: Safari *Details einblenden → Website besuchen*, Chrome *Erweitert → Weiter zu …*.
3. Mit `alice`/`alice` anmelden, Aufnahme starten, Mikrofon erlauben.
4. Code ändern → die Seite am Handy aktualisiert sich wie am Rechner.

Hinweise:
- Die Zertifikatswarnung kommt nach jedem Neustart von Vite wieder (neues Zertifikat).
- „Zum Home-Bildschirm“ (PWA) und Hintergrundaufnahmen verhalten sich mit selbstsigniertem Zertifikat nicht immer wie in Produktion. Für Langzeit- und Gerätetests den Server-Aufbau aus [deployment.md](deployment.md) nehmen.
- Debuggen am Handy: Android per USB und `chrome://inspect` am Rechner; iPhone per Kabel und Safari am Mac (*Entwickler*-Menü).

## 6. Häufige Probleme

| Problem | Lösung |
|---|---|
| `port is already allocated` / Port belegt | Anderen Port wählen (Abschnitt 2 bzw. 3), `docker ps` zeigt, wer ihn belegt. |
| Login schlägt fehl | `AUTH_MODE=dev` und `DEV_USERS` in `.env` prüfen; bei `ldap` ist das Firmennetz nötig. |
| Meeting bleibt bei „Transkription“ stehen | `http://localhost:8000/api/health?deep=1`: `wlk` und `llm` müssen `ok` sein, sonst VPN/Firmennetz prüfen. |
| Handy: Mikrofon-Button tut nichts | Seite läuft nicht über `https://` oder die Zertifikatswarnung wurde nicht bestätigt. |
| Handy erreicht den Rechner nicht | Firewall-Regel für 5173, gleiches WLAN, Gäste-WLAN trennt Geräte oft voneinander. |
| Frontend-Änderung kommt im Docker nicht an | Container neu starten; `CHOKIDAR_USEPOLLING` muss in `compose.dev.yaml` gesetzt sein. |
| PDF-Fehler ohne Docker unter Windows | WeasyPrint-Bibliotheken fehlen; PDF-Tests über Docker machen. |
