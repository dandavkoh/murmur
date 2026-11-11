# AGENTS.md – Backend

Gilt zusätzlich zur [Root-AGENTS.md](../AGENTS.md). Zielbild: [docs/architecture.md](../docs/architecture.md).

## Stack

Python 3.13 · uv · FastAPI · Pydantic v2 / pydantic-settings · SQLModel + Alembic (SQLite, WAL) · ldap3 · httpx · websockets · litellm · Jinja2 + WeasyPrint · aiosmtplib · ffmpeg (Systempaket).

## Befehle

```bash
uv sync                                   # Abhängigkeiten
uv run fastapi dev app/main.py            # Dev-Server mit Reload, Port 8000
uv run pytest                             # Tests
uv run pytest -k ownership -x             # gezielt
uv run ruff check --fix && uv run ruff format
uv run alembic revision --autogenerate -m "add xyz"   # Migration erzeugen
uv run alembic upgrade head               # passiert auch automatisch beim Start
uv add <paket>  /  uv add --dev <paket>   # Dependencies (nie pip)
```

`.env` liegt im Repo-Root. `config.py` lädt `../.env` bzw. die Umgebung (Docker).

## Struktur

```
app/
  main.py        App-Factory, Lifespan (Migration, Worker, Retention), Router, Static-Files
  config.py      Settings – EINZIGE Quelle für Konfiguration
  db.py          Engine, Session-Dependency
  models.py      Alle SQLModel-Tabellen + Enums
  deps.py        current_user, owned_meeting, readable_meeting  ← jede Meeting-Route nutzt eine davon
  auth.py        LDAP/Dev-Auth, Session-JWT
  storage.py     Dateipfade & Chunk-Append unter DATA_DIR
  media.py       ffprobe/ffmpeg (Dauer, Parts zusammenfügen), nur create_subprocess_exec
  events.py      In-Process-Broadcaster für SSE
  worker.py      DB-Job-Queue, Job-Handler-Registry
  asr.py         murmur-asr-Client (Batch, NDJSON) + ffmpeg; live.py: Live-Vorschau (WS)
  llm.py         complete_json() – EINZIGER Weg zum LLM
  speakers.py    Sprecher-Vorschläge
  summarize.py   Chunking, Map-Reduce, Ref-Validierung
  pdf.py mail.py retention.py
  routes/        dünne HTTP-Schicht (auth, me, meetings, directory, system)
  prompts/       Prompt-Dateien (*.md), versioniert
  templates/     PDF- und Mail-Templates
migrations/      Alembic
tests/           pytest; fake_asr.py, Fixtures (sample_speech.wav)
```

Flach halten: Ein Modul pro Verantwortung, neue Pakete nur, wenn ein Modul > ~400 Zeilen wird.

## Regeln

- **Englisch im Code:** Bezeichner, Kommentare, Docstrings, Logs und Tests sind Englisch. Deutsch sind nur nutzersichtbare Texte (Fehler-`message`, `meeting.error`, Mail/PDF-Templates).
- **Routen sind dünn:** Validieren, Service-Funktion aufrufen, Response-Modell zurückgeben. Jede Route hat ein `response_model`, `summary`/`description` und dokumentierte Fehlercodes, weil Frontend **und externe Clients** ihre Typen aus OpenAPI generieren.
- **Auth:** Routen nutzen nur `Depends(current_user)` bzw. `owned_meeting`/`readable_meeting`. Diese akzeptieren Cookie und Bearer-Token gleichermaßen, und keine Route prüft selbst, woher der Nutzer kommt.
- **Fehler** werden über `ApiError(code, message, status)` geworfen und als `{"detail": {"code", "message"}}` ausgegeben. `code` ist ein stabiler snake_case-Bezeichner.
- **Ownership:**
  - Meeting-Routen holen das Meeting **nur** über `Depends(owned_meeting)` (ändernd) oder `Depends(readable_meeting)` (nur lesend, auch für Viewer geteilter Meetings, architecture.md §8.2).
  - Listen filtern immer mit `Meeting.owner_id == user.id` bzw. einer Freigabe in `meeting_share`.
  - Für jede neue Meeting-Route kommt ein Fall in den Ownership-Matrix-Test.
- **Fremd = 404**, nicht 403.
- **LLM:**
  - nur `llm.complete_json(...)`
  - Prompts als Dateien in `prompts/`, nicht als String im Code
  - keine `if provider == ...`-Logik
  - `LLM_EXTRA_BODY` wird unverändert durchgereicht
- **Faktentreue:** Summary-Einträge ohne gültige Segment-`refs` werden verworfen. Diese Prüfung bleibt im Code und hat Tests.
- **Langlaufendes** gehört in Jobs (`worker.py`), nie in den Request. Jobs müssen idempotent sein: Ein Neustart mitten im Job führt zum erneuten Ausführen von vorn.
- **Async:**
  - I/O-Code ist async.
  - Blockierendes (ldap3, WeasyPrint, SQLite-Session) läuft per `run_in_threadpool` / `asyncio.to_thread`.
  - ffmpeg läuft als `asyncio.create_subprocess_exec`, **nie** `shell=True`.
- **Ein Prozess:** Uvicorn mit genau einem Worker (In-Process-Queue und Broadcaster). Nicht auf mehrere Worker umstellen, ohne architecture.md §2.2 umzusetzen.
- **Fehler für Nutzer** sind kurze deutsche Texte in `meeting.error`; technische Details gehören ins Log.
- **Logging:** keine Passwörter, keine Session-Tokens, keine Transkriptinhalte auf INFO.

## Tests

- `pytest` + `httpx.AsyncClient` (ASGI-Transport). Jede Test-Session bekommt eine frische SQLite-Datei und ein temporäres `DATA_DIR`.
- **Externe Dienste werden in Tests nie echt aufgerufen:**
  - LDAP: `ldap3` mit `MOCK_SYNC`
  - murmur-asr: `tests/fake_asr.py`
  - LLM: `litellm` mit `mock_response`
  - SMTP: `aiosmtpd`
- Manuelle Checks gegen die echten Dienste (murmur-asr, LLM, AD) werden nicht in pytest geprüft. Prüfbefehle für murmur-asr: [docs/asr.md](../docs/asr.md#prüfen).
- Pflicht-Testarten: Ownership-Matrix, Chunk-Protokoll, Worker-Neustart, Ref-Validierung.
