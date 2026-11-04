# Roadmap Backend

Reihenfolge: **backend01 → backend10**, danach Frontend und dann Integration (siehe [AGENTS.md](../AGENTS.md)).
Pro Session wird **genau eine Phase** umgesetzt. Nach Abschluss die Checkboxen abhaken, `Status` auf ✅ setzen und unter „Notizen“ festhalten, was vom Plan abweicht.

Status-Legende: ⬜ offen · 🟨 in Arbeit · ✅ fertig

---

## backend01 – Projekt-Skeleton & Tooling

**Status:** ✅
**Ziel:** Lauffähiges, leeres FastAPI-Backend mit Config, Tests, Lint und Docker-Basis.

- [x] Git-Submodul prüfen bzw. anlegen: `git submodule add https://github.com/QuentinFuxa/WhisperLiveKit external/WhisperLiveKit`
- [x] `backend/pyproject.toml` mit uv (Python 3.13). Deps: `fastapi[standard]`, `pydantic-settings`. Dev-Deps: `pytest`, `pytest-asyncio`, `ruff`.
- [x] `app/main.py` (App-Factory, `/api` Router, `GET /api/health`), `app/config.py` (`Settings` per pydantic-settings, **alle** Variablen aus architecture.md §12, Validierung von Pflichtfeldern)
- [x] `.env.example` im Repo-Root: vollständig und kommentiert, gruppiert wie architecture.md §12. LDAP-Werte als Beispiel, **Passwörter leer**.
- [x] Statisches Ausliefern von `app/static` mit SPA-Fallback (wenn das Verzeichnis existiert)
- [x] Logging-Setup (`LOG_LEVEL`, strukturierte einzeilige Logs)
- [x] `ruff` Config (lint + format), `pytest` Config, erster Test für `/api/health`
- [x] `Dockerfile` (Root, Multi-Stage vorbereitet; Frontend-Stage darf noch fehlen bzw. optional sein), `compose.yaml` mit Service `app` + Volume `murmur-data`
- [x] `.vscode/`: `extensions.json`, `settings.json` (Ruff als Python-Formatter, Interpreter `backend/.venv`), `launch.json` („Backend: FastAPI“ mit debugpy), `tasks.json`

**Akzeptanz:** `cd backend && uv run fastapi dev app/main.py` startet; `uv run pytest` und `uv run ruff check` sind grün; `docker compose up --build` liefert `GET /api/health` → `200`.

**Notizen:**
- Submodul `external/WhisperLiveKit` war bereits vorhanden (v0.2.26-108), nichts angelegt.
- `.env.example` enthält alle Variablen aus §12; Pflicht: `SESSION_SECRET` (min. 32 Zeichen), bei `AUTH_MODE=ldap` zusätzlich `LDAP_APP_PASSWORD`, bei `dev` `DEV_USERS`. Fehlende Werte beenden den Start mit klarer Meldung. Leere Werte in `.env` gelten als „nicht gesetzt“ (`env_ignore_empty`).
- Zusätzlich zu `app/config.py`: `app/logging_setup.py`. SPA-Fallback ist per Test abgedeckt (inkl. Path-Traversal und `/api/*` → 404).
- Dockerfile: bewusst ohne Frontend-Stage und ohne ffmpeg/WeasyPrint-Libs (kommen mit frontend bzw. backend04/09). `.dockerignore` ergänzt.
- Compose-Test: Host-Port 8000 war lokal belegt, geprüft über Override auf 8099 → `GET /api/health` 200. Caddy folgt später.
- `.vscode/settings.json` nutzt den Windows-Interpreterpfad `backend/.venv/Scripts/python.exe` (Linux/macOS: `bin/python`).

---

## backend02 – Datenbank, Modelle, Storage

**Status:** ✅
**Ziel:** Datenmodell aus architecture.md §3 inkl. Migrationen und Dateiablage.

- [x] SQLModel-Modelle in `app/models.py`: `User`, `Meeting`, `AudioPart`, `Segment`, `Speaker`, `Summary`, `Job` (Enums für Status/Source/Kind)
- [x] `app/db.py`: Engine aus `DATABASE_URL`, SQLite mit `journal_mode=WAL`, `foreign_keys=ON`, `busy_timeout`; Session-Dependency
- [x] Alembic eingerichtet (`backend/migrations`), erste Migration; beim App-Start `alembic upgrade head`
- [x] `app/storage.py`: Pfade unter `DATA_DIR/audio/<meeting_id>/`, `append_chunk`, `delete_meeting_files`, Größenprüfung `MAX_UPLOAD_MB`
- [x] Tests: Migration auf leere DB, CRUD-Smoke, Storage-Append

**Akzeptanz:** Frische DB entsteht automatisch beim Start; Tests grün.

**Notizen:**
- Zusätzlich zu den Aufgaben: Tabelle `api_token` und `user.ad_checked_at` (architecture.md §3) sind bereits im Modell und in der ersten Migration `0001`; backend03 braucht dafür keine neue Migration.
- Fremdschlüssel mit `ON DELETE CASCADE`; Meeting löschen entfernt Segmente, Sprecher, Summaries, Jobs, Audio-Parts. Dateien löscht `storage.delete_meeting_files` (Aufrufer muss beides tun).
- Zeitstempel sind UTC-aware (`models.utcnow`, SQLModel `UTCDateTime`).
- `MAX_UPLOAD_MB` gilt pro Meeting (Summe aller Audiodateien); `append_chunk` schreibt bei Überschreitung nichts. Meeting-IDs werden als UUID validiert (Schutz vor Path-Traversal).
- Migration läuft im Lifespan (`run_migrations`), nicht beim Import; `alembic.ini` + `migrations/env.py` lesen `DATABASE_URL` aus den Settings. Keine neue Konfiguration nötig.
- Zusatz in `storage.py`: `delete_audio` (nur Rohaudio, für Retention), `pdf_path`, `audio_size`.


---

## backend03 – Authentifizierung (LDAP/AD) & Ownership

**Status:** ✅
**Ziel:** Login mit Windows-Konto, Session-Cookie, und eine zentrale Ownership-Prüfung.

- [x] `app/auth.py`: LDAP-Flow nach architecture.md §8 mit `ldap3`. Filter-Escaping (`escape_filter_chars`), optional `LDAP_USE_TLS` (LDAPS/StartTLS), optional `LDAP_REQUIRED_GROUP`.
- [x] `AUTH_MODE=dev` mit `DEV_USERS`, lautes Warn-Log beim Start
- [x] Session-JWT (HS256, `SESSION_SECRET`) im Cookie `murmur_session` (HttpOnly, Secure außer bei localhost-Dev, SameSite=Lax)
- [x] Routen: `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`. User-Upsert beim Login (Username lowercase).
- [x] `GET/PATCH /me/settings` (`email_summary`)
- [x] `app/deps.py`: `current_user` (Session-Cookie **oder** `Authorization: Bearer`), `owned_meeting(meeting_id)` → 404 wenn fremd/unbekannt
- [x] Persönliche API-Tokens nach architecture.md §8.1:
  - Modell `ApiToken` + Migration, Hash-only-Speicherung
  - `GET/POST/DELETE /me/tokens`
  - `API_TOKEN_MAX_DAYS`, `last_used_at`
  - AD-Abgleich bei Token-Nutzung höchstens alle 24 h (`user.ad_checked_at`)
- [x] Einheitliches Fehlerformat `{"detail": {"code", "message"}}` (Exception-Handler)
- [x] Login-Bremse (5 Fehlversuche → 5 min, in-memory)
- [x] `GET /directory/search?q=` (Service-Bind, max. 10 Treffer: Name, Mail; Escaping!)
- [x] Tests:
  - Dev-Login, falsches Passwort, Sperre
  - `/auth/me` ohne Cookie → 401
  - LDAP-Flow gegen `ldap3` MOCK_SYNC-Strategie
  - Token: gültig, widerrufen, abgelaufen, deaktiviertes AD-Konto → 401

**Akzeptanz:** Login per Dev-User und (manuell geprüft) per echtem AD-Konto funktioniert; `curl -H "Authorization: Bearer mur_…" /api/auth/me` liefert den Token-Besitzer; Tests grün. Passwörter und Tokens tauchen nirgends in Logs auf.

**Notizen:**
- Fix aus backend02: `api_token.user_id` und `meeting.owner_id` waren als `String` statt `Integer` deklariert (Modell + Migration `0001`). Folge: `owner_id` kam als `'1'` zurück und `owned_meeting` hätte eigene Meetings als 404 abgelehnt. `0001` wurde direkt korrigiert (nichts ist deployed). Wer eine alte lokale DB hat, löscht sie.
- Routen sind synchrone `def`-Funktionen (FastAPI führt sie im Threadpool aus), weil ldap3 und die SQLite-Session blockieren.
- Mock-Strategie: `auth._server` und `auth._LDAP_STRATEGY` werden in Tests auf `MOCK_SYNC` umgebogen. Der Gruppenfilter (`memberOf` mit `LDAP_MATCHING_RULE_IN_CHAIN`) wird vom Mock nicht ausgewertet und nur als Filterstring getestet (inkl. Escaping).
- Bewusste Grenzen (`ponytail:`-Kommentare): Login-Bremse ist In-Memory (ein Prozess). Ist AD beim Token-Abgleich nicht erreichbar, antwortet die API fail-closed mit 503 `directory_unavailable`.
- Der AD-Abgleich (höchstens alle 24 h) gilt für API-Tokens **und** Session-Cookies (Review-Ergebnis: sonst überlebt ein Cookie das Ausscheiden bis zu 30 Tage).
- Security-Review: LDAP-TLS prüft jetzt das Zertifikat (`CERT_REQUIRED`, System-CAs), Login-Bremse ist thread-sicher und räumt auf, Usernamen kommen kanonisch aus AD, LDAP-Suchfehler ergeben 503 statt 401. Offen/bewusst: `LDAP_USE_TLS` bleibt per Default `false` (Vorgabe architecture.md §12, in `.env` auf `true` setzen); ein Bearer-Token darf weitere Tokens anlegen (kein Cookie-Zwang, damit die Auth-Quelle egal bleibt).
- `last_used_at` wird höchstens einmal pro Minute geschrieben (kein DB-Write pro Chunk-Upload).
- Fehlerformat gilt auch für 404/422 des Frameworks (`not_found`, `validation_error`); OpenAPI zeigt für 422 weiterhin das Standardschema von FastAPI.
- **Manuell mit echtem AD zu prüfen (Nutzer):** Login, `/auth/me`, Token anlegen, `/auth/me` per Bearer.

---

## backend04 – Meetings-API & Audio-Ingest

**Status:** ✅
**Ziel:** Meetings anlegen, Audio per Chunk-Protokoll empfangen (live & Upload), verwalten.

- [x] `POST /meetings`, `GET /meetings` (Cursor-Pagination, Suche `q` über Titel), `GET/PATCH/DELETE /meetings/{id}`
- [x] Chunk-Protokoll nach architecture.md §4: `GET /parts/{part}`, `PUT /parts/{part}/chunks/{seq}` (idempotent, 409 mit `next_seq`). Neuer Part schließt den vorherigen.
- [x] `POST /meetings/{id}/finish`: Parts schließen, `duration_s` per `ffprobe` bestimmen, Job `transcribe` einreihen, Status `queued`
- [x] `GET /meetings/{id}/audio` mit HTTP-Range (für mehrere Parts: on demand per ffmpeg zu einer Datei zusammenfügen und cachen)
- [x] `GET /config` (Feature-Flags)
- [x] Löschen entfernt DB-Zeilen + Dateien
- [x] **Ownership-Testmatrix:** Für jede Meeting-Route bekommt User B für Meetings von A eine 404
- [x] Tests: Chunk-Reihenfolge, Duplikat, Lücke → 409, Größenlimit, zwei Parts

**Akzeptanz:** Mit `curl` und einem API-Token lässt sich eine WAV-Datei in Slices **und** als einzelner Chunk hochladen und abschließen (Ablauf aus architecture.md §8.1); Meeting steht auf `queued`; Ownership-Matrix grün (mit Cookie und Token).

**Notizen:**
- Chunk-409 trägt `next_seq` in `detail` (neben `code`/`message`); `ApiError` hat dafür ein optionales `extra`. Fehlercode `chunk_out_of_order`.
- Weitere Fehlercodes: `meeting_not_open` (409, nach finish), `part_closed` (409), `part_not_found` (404, Part-Index nur bestehend oder höchster+1), `empty_chunk` (422), `upload_too_large` (413), `no_audio`/`audio_unreadable` (422), `audio_not_ready` (409), `audio_deleted` (410), `media_tool_missing` (503).
- Alle Parts liegen als `part-NNN.<ext>` (Ext aus MIME), auch bei Datei-Upload (architecture.md §2.4 nannte `upload.<ext>`). `POST /meetings` legt Part 0 mit der MIME an, neue Parts erben sie.
- Chunk-Body wird gestreamt (`storage.append_stream`) und bei Fehler/Abbruch auf die DB-Größe zurückgekürzt; pro Part serialisiert ein In-Process-Lock parallele PUTs.
- `finish` ist idempotent. Liefert `ffprobe` keine Dauer (typisch bei MediaRecorder-WebM), bleibt `duration_s` leer; backend05 setzt sie nach der Normalisierung.
- Mehrere Parts: `merged.m4a` (AAC 64k, ffmpeg `concat`-Filter) wird beim ersten `GET /audio` erzeugt und gecacht. Audio ist erst nach `finish` abrufbar.
- `tests/fixtures/sample_speech.wav` existierte nicht: synthetisches 3-s-Signal (16 kHz mono), **kein echtes Sprachsample**; für backend05 durch eine echte Aufnahme ersetzen.
- Dockerfile installiert jetzt ffmpeg. Lokal wurde ffmpeg per `winget install Gyan.FFmpeg` nachinstalliert; die Merge-Tests werden ohne ffmpeg übersprungen, die übrigen nutzen dann einen WAV-Header-Stub für ffprobe.
- Geprüft: curl-Ablauf aus §8.1 gegen laufenden Server (Token, Einzel-Chunk und 40-kB-Slices, Duplikat 200, Lücke 409, finish → `queued`, Range 206, fremder User 404). `ruff check`, `ruff format --check`, `pytest` grün (84 Tests).



---

## backend05 – Job-Worker & Transkriptions-Pipeline

**Status:** ✅
**Ziel:** Neustart-sicherer Worker, der gespeichertes Audio über WhisperLiveKit transkribiert.

- [x] **Spike zuerst** (Ergebnis in architecture.md §14 eintragen): WLK-Code in `external/WhisperLiveKit` lesen und gegen `WLK_BASE_URL` testen.
  - Eingabeformat am `/asr`-WS (webm/opus vs. PCM), Endesignal, Form der `lines`/Sprecher-IDs, Sprachparameter
  - Verhalten bei 1–4 h Audio und bei schneller-als-Echtzeit-Einspeisung
  - Vergleich mit `POST /v1/audio/transcriptions` (`diarized_json`)
  - Entscheidung WS vs. Batch dokumentieren
- [x] `app/worker.py`:
  - asyncio-Loop im Lifespan, `WORKER_CONCURRENCY`
  - Job-Claim atomar (`UPDATE … WHERE status='queued' … RETURNING`)
  - Retry mit Backoff, `JOB_MAX_ATTEMPTS`
  - beim Start `running` → `queued`
  - `POST /meetings/{id}/retry`
- [x] `app/events.py`: In-Process-Broadcaster (pro Meeting `asyncio.Queue`s); `GET /meetings/{id}/events` als SSE mit initialem Status-Event und Heartbeat
- [x] `app/wlk.py`:
  - ffmpeg-Subprocess (Parts zusammenfügen, normalisieren) → Stream zu WLK
  - Ergebnisse sammeln, Labels auf `A`, `B` … normalisieren
  - Segmente speichern, Fortschritt (`progress`, `status_detail`) melden
- [x] Job-Kette: `transcribe` → reiht `speakers` ein (Stub bis backend07)
- [x] `tests/fake_wlk.py`: minimaler Fake-WLK-Server (WS + Batch) für Tests
- [x] Tests: Pipeline gegen Fake-WLK, Worker-Neustart mitten im Job, Retry/Failed

**Akzeptanz:** Hochgeladene `sample_speech.wav` landet als Segmente mit Sprechern in der DB; ein Kill des Prozesses während der Transkription führt nach Neustart zu einem erfolgreichen Abschluss.

**Notizen:**
- **Spike-Ergebnis** (Details in architecture.md §14): WS `/asr`, Eingabe **WebM/Opus** (PCM/WAV-Stream liefern 0 Zeilen), Einspeisung **auf 4× Echtzeit gedrosselt**. Gemessen an 11 min nicht-repetitiver Zwei-Sprecher-TTS mit bekanntem Referenztext: WS gedrosselt 84,6–85,5 % Wortabdeckung und 100 % Sprecher, Batch 85,1 % / 100 % – gleichwertig. Ungebremstes WS bricht mit „keepalive ping timeout“ ab. Die frühen Auffälligkeiten (0 Segmente, Abschneiden) kamen vom Testaudio (Wiederholungen) und von zeitweise leeren/abgeschnittenen Antworten des gemeinsam genutzten WLK-Servers; dafür gibt es jetzt eine automatische Neu-Anforderung. **Nicht geprüft:** echte Aufnahme (Raum, Überlappung), >11 min distinkte Sprache.
- Fortschritt: ffmpeg `-progress` liefert die gesendete Position; `progress = transkribiert / gesendet`, die Gesamtdauer ist erst am Ende bekannt (`meeting.duration_s` wird dann gesetzt, auch bei MediaRecorder-WebM ohne Dauer).
- `transcribe` ersetzt Segmente/Sprecher transaktional (idempotent bei Neustart/Retry) und reiht `speakers` ein. Der `speakers`-Handler ist ein **Stub** (setzt das Meeting auf `done`); backend07/08 ersetzen ihn und hängen `summarize` an.
- Leere/abgeschnittene WLK-Antworten (kein Segment, oder bei ≥ 120 s Audio weniger als 50 % Abdeckung) werden bis zu 2× sofort neu angefordert; bleibt es leer, scheitert der Job mit „Im Audio wurde keine Sprache erkannt.“ (normale Versuche/Backoff, dann `failed` mit dieser Meldung); ein nicht-leeres, aber lückenhaftes Ergebnis wird nach den Wiederholungen übernommen.
- Graceful Shutdown: uvicorn läuft mit `--timeout-graceful-shutdown 5` (Dockerfile), damit offene SSE-Streams das Herunterfahren nicht blockieren; danach stellt der Worker laufende Jobs ohne Versuchszähler zurück. **Nur indirekt geprüft:** der Prozess-Kill-Test deckt den harten Abbruch ab, das SIGTERM-Verhalten lässt sich auf Windows nicht testen.
- `WORKER_ENABLED` (neu, `.env.example`, §12) schaltet den Worker ab; die Tests nutzen das. Poll-Intervall 2 s.
- SSE: `GET /meetings/{id}/events` sendet erst einen `status`-Snapshot, dann `status`-Events und alle 15 s einen Kommentar-Heartbeat; `live`-Events folgen in backend06.
- `POST /meetings/{id}/retry`: nur bei `failed` (sonst 409 `not_failed`), `audio_deleted` → 410.
- `websockets` ist jetzt explizite Dependency.
- Geprüft: Pipeline gegen Fake-WLK, **Prozess-Kill** (`tests/test_worker_kill.py`: echter uvicorn-Subprozess, harter Kill mitten in der WLK-Session, Neustart → `done`, `attempts=1`), Live-Lauf gegen `mai.manner.local:9020` mit 33-s-TTS (4 Segmente, Sprecher A/B, Dauer 33 s).
- `tests/fixtures/tts_meeting.ogg`: 33-s-Zweisprecher-TTS für manuelle WLK-Checks (`sample_speech.wav` bleibt das 3-s-Signal, auf dem die Meetings-Tests aufbauen).


---

## backend06 – Live-Vorschau

**Status:** ✅
**Ziel:** Während einer Live-Aufnahme Transkript nahezu in Echtzeit an den Client streamen.

- [x] Live-Bridge: Beim ersten Chunk eines `live`-Parts WLK-WS-Session öffnen, eingehende Chunks weiterreichen, Session bei Part-Ende/`finish` sauber schließen
- [x] Ergebnisse als SSE-Event `live` broadcasten, Snapshot gedrosselt (≤ 1×/5 s) in `meeting.live_snapshot` speichern
- [x] Ausfall der Live-Session darf den Ingest **nie** stören (Fehler nur loggen, Vorschau-Status `degraded` melden)
- [x] Hintergrund-Task: `recording`-Meetings ohne Chunk seit `STALE_RECORDING_HOURS` automatisch `finish`en
- [ ] Optional hinter `REUSE_LIVE_TRANSCRIPT`: lückenlose Single-Part-Session als finales Transkript übernehmen
- [x] Tests mit Fake-WLK: Live-Events kommen an; WLK-Abbruch → Ingest läuft weiter

**Akzeptanz:** Chunks per Skript senden → SSE-Client sieht Live-Text; WLK stoppen → Upload funktioniert weiter.

**Notizen:**
- `app/live.py`: `feed()` wird nach dem Commit eines `live`-Chunks aufgerufen (Slice aus der Part-Datei gelesen), ist synchron, ohne I/O und schluckt jeden Fehler; die WLK-Session läuft in einem eigenen Task (Queue mit 200 Chunks, voll = `degraded`). Pro Audio-Part eine Session (Part = ein WebM-Strom mit Header in Chunk 0). `finish`/`DELETE` schließen sie im Hintergrund.
- SSE `live`-Event: `{state: ok|degraded, segments: [{part,start_s,end_s,speaker,text}], buffer}`; `buffer` ist der noch unbestätigte Text. Pro WLK-Nachricht ein Event (unveränderte Payloads werden nicht erneut gesendet). Nach dem `status`-Snapshot wird der gespeicherte `live_snapshot` wiederholt, damit ein neu verbundener Client den bisherigen Text sieht. Snapshot höchstens alle 5 s, nicht mehr beim Schließen.
- Grenzen (`ponytail`-Kommentar in `live.py`): Sprecher-Labels und Zeiten starten pro Part neu; ein Part, der nicht mit `seq 0` beginnt (z. B. nach Server-Neustart), hat keine Vorschau (`degraded`); beim Teilewechsel wird der Rest des alten Parts nicht mehr angezeigt; Chunks > 1 MB werden nicht weitergereicht.
- Idle-Timeout: 120 s ohne Chunk → WLK-Session wird freigegeben, der Part hat danach keine Vorschau (`degraded`; ein WebM-Strom lässt sich ohne Header nicht neu starten). Ein nicht weitergereichter Chunk (Lesefehler) markiert die Vorschau ebenfalls als `degraded`. Chunks, die mit `finish`/`DELETE` racen, öffnen keine neue Session (`_closed`). Review (`code-reviewer`): keine CRITICAL/HIGH, die MEDIUM-Funde sind behoben. **Offen (LOW):** ~~ein Stale-Meeting mit unlesbarem Audio wird alle 10 min erneut versucht~~ (behoben in backend07: `audio_unreadable` setzt das Meeting auf `failed` „Die Aufnahme ist nicht lesbar.“; `ponytail`: jeder ffprobe-Fehler zählt, auch ein vorübergehender); ein Snapshot-Schreibzugriff kann den inline-Commit des Chunk-PUTs kurz auf SQLite warten lassen.
- Stale-Sweep: alle 10 min; letzte Aktivität = jüngste Änderung der Audiodateien (in der DB gibt es keinen Chunk-Zeitstempel, daher keine Migration), sonst `created_at`. Mit Audio → `finish_meeting`, ohne Audio → `failed` („Die Aufnahme enthielt kein Audio.“).
- **Nicht umgesetzt:** `REUSE_LIVE_TRANSCRIPT` (optional, „später“ laut architecture.md §5.3); die Einstellung bleibt wirkungslos, spätere Phase.
- Geprüft (manuell, uvicorn + `curl -N`): `sample_speech.wav` ist nur 3 s lang und als WAV-Strom liefert WLK 0 Zeilen (Spike), daher stattdessen `tests/fixtures/tts_meeting.ogg` → WebM/Opus, in 12 Chunks à ~3 s in Echtzeit per PUT gesendet. **Echter WLK** (`mai.manner.local:9020`): 35 `live`-Events, Text und Sprecher A/B kamen während der Aufnahme an, Snapshot gespeichert (4 Segmente), danach `finish` → `done`. **WLK nicht erreichbar:** alle 12 PUTs 200 in ~25 ms, genau ein `live`-Event `degraded`, Warnung im Log, Audio abrufbar, `finish` → `queued`. Ein WLK-Abbruch mitten in der Session ist per Test mit Fake-WLK abgedeckt. `ruff`, `pytest` grün (132 Tests).



---

## backend07 – Sprecher-Zuordnung

**Status:** ✅
**Ziel:** Sprecher benennen, mit LLM-Vorschlägen.

- [x] `app/llm.py`:
  - `complete_json(messages, schema)` über LiteLLM, Settings aus `.env`, `LLM_EXTRA_BODY` durchreichen
  - `<think>`-Strip, Pydantic-Validierung mit einem Reparatur-Retry
  - keinerlei anbieterspezifischer Code
- [x] `app/speakers.py` + Prompt `prompts/speakers.md`: pro Label Beispielzitate + Namensnennungen → `suggested_name`, `reason`
- [x] Job `speakers` (Fehler hier sind **nicht** fatal → weiter mit `summarize`)
- [x] `GET /meetings/{id}/speakers` (inkl. Redeanteil und 3 Beispielzitaten), `PUT` (Namen setzen)
- [x] Tests mit `litellm`-`mock_response`

**Akzeptanz:** Für `sample_speech.wav` werden „Steve“/„Katie“ vorgeschlagen; Umbenennen per API funktioniert.

**Notizen:**
- `app/llm.py`: `complete_json(messages, schema)` über `litellm.acompletion`; Modell, Base, Key, Max-Tokens, Timeout aus Settings (Temperatur 0.1 als Vorgabe, änderbar über `LLM_EXTRA_PARAMS`), `LLM_EXTRA_BODY` unverändert als `extra_body`. Kein `response_format` (nicht jeder OpenAI-kompatible Server kennt es), das JSON wird per Prompt verlangt und aus der Antwort geschnitten (`<think>…</think>` bzw. nur `</think>`, Code-Fences, Text drumherum). Bei Validierungsfehler genau **ein** Reparatur-Retry mit der Fehlermeldung, danach `LLMError`. Ohne `LLM_API_KEY` wird der Platzhalter `not-needed` übergeben (die Client-Bibliothek verlangt einen Key).
- **litellm lädt beim Import `.env` in `os.environ`** (DEV-Modus); das würde `Settings` unterlaufen und brach einen Config-Test. `llm.py` setzt daher `LITELLM_MODE=PRODUCTION` vor dem Import.
- `app/speakers.py` + `prompts/speakers.md`: das LLM bekommt das Transkript als `[A] text` (am Kontextbudget abgeschnitten, `ponytail`: Namen fallen meist früh) und liefert `{label, suggested_name|null, reason}`. Im Code erzwungen: unbekannte Labels werden ignoriert, ein Name, dessen erstes Wort im Transkript nicht vorkommt, wird verworfen („nichts erfinden“). Es wird nur `suggested_name` geschrieben, nie `name`; ein erneuter Lauf überschreibt alte Vorschläge (idempotent).
- Job `speakers`: jeder Fehler wird geloggt und ist nicht fatal. (In backend08 reiht er danach `summarize` ein.)
- `GET /meetings/{id}/speakers` → `[{label, name, suggested_name, suggestion_reason, share, quotes}]` (`share` = Sprechzeitanteil, `quotes` = die 3 längsten Segmente); `PUT` setzt `name` für die übergebenen Labels (leer/`null` löscht; unbekanntes Label → 422 `unknown_speaker`). Neue Datei `routes/speakers.py`, Ownership-Matrix ergänzt. `litellm` ist neue Dependency (steht im Stack).
- Tests: `conftest.fake_llm` (autouse) beantwortet jeden litellm-Aufruf über `mock_response`; so kann kein Test das echte LLM erreichen.
- **Geprüft gegen das echte LLM** (`mai01.manner.local:8000`, `Qwen3.8-27B-NVFP4`): `suggest()` auf einem Transkript mit „I'm Steve“ / „thank you Katie“ → A = Steve, B = Katie, mit plausiblen Begründungen. **Abweichung von der Akzeptanz:** `sample_speech.wav` ist ein 3-s-Signal ohne Sprache (WLK liefert 0 Segmente) und `tts_meeting.ogg` enthält keine Namen; ein Lauf mit „Steve“/„Katie“ auf echtem Audio war daher nicht möglich, das Transkript wurde von Hand angelegt. `ruff` und `pytest` grün (145 Tests).
- Review (`python-reviewer`): keine CRITICAL; behoben: Namen müssen als ganze Wörter (jedes Namenswort) im Transkript stehen, Segmenttext wird einzeilig (kein gefälschtes `[B]`), Namen aus Vorschlag und `PUT` werden normalisiert (einzeilig, keine Steuerzeichen, ≤ 100), doppelte Labels → 422 `duplicate_speaker`, keine Transkript-Inhalte in Fehler-Logs, leere `choices`/leeres Transkript abgefangen, Sweep prüft den Status vor `failed`. **Offen (LOW):** `reason` ist freier LLM-Text (nur gekürzt); JSON-Extraktion per erster `{` bis letzter `}` (Fehlschlag → Reparatur-Retry). `ruff`/`pytest` grün (154 Tests).


---

## backend08 – Zusammenfassung (Map-Reduce mit Belegen)

**Status:** ✅
**Ziel:** Faktentreues, strukturiertes Protokoll auch für mehrstündige Meetings.

- [x] `app/summarize.py` nach architecture.md §6:
  - Transkript-Formatierung `[S0042 00:12:03 A] …`
  - Token-Budget per `litellm.token_counter`, Single-Pass oder Map → Reduce (hierarchisch, falls nötig)
- [x] Prompts `prompts/summary_single.md`, `summary_map.md`, `summary_reduce.md` (Regeln: nur Fakten, `null` statt raten, Sprecher als `@A`, Sprache `SUMMARY_LANGUAGE`)
- [x] Pydantic-Schema `SummaryContent`; Einträge ohne gültige `refs` verwerfen (und zählen/loggen)
- [x] Fortschritt „Fasse Abschnitt n/m zusammen“; Titel übernehmen, wenn der User keinen gesetzt hat
- [x] Job `summarize` → bei Erfolg `done`, reiht `email` ein (Stub bis backend09)
- [x] `GET /meetings/{id}/summary` (neueste Version), `POST …/summary/regenerate` (neue Version)
- [x] Tests:
  - Chunking-Grenzen (Unit)
  - Ref-Validierung verwirft erfundene Einträge
  - Map-Reduce-Pfad mit kleinem `LLM_CONTEXT_TOKENS` und `mock_response`
- [x] Manueller Qualitätscheck mit echtem LLM und einem ≥ 1 h Transkript, Ergebnis kurz in „Notizen“

**Akzeptanz:** Ein 2-h-Transkript wird ohne Kontextfehler zusammengefasst; jede Aufgabe/jeder Beschluss hat gültige Belege.

**Notizen:**
- `app/summarize.py`: Zeilen `[S0042 00:12:03 A] …` (einzeilig, ≤ 4000 Zeichen), Budget = `LLM_CONTEXT_TOKENS − LLM_MAX_OUTPUT_TOKENS − Systemprompt − 300`, gezählt per `litellm.token_counter` (über `llm.count_tokens`) **+ 20 %** Sicherheitszuschlag. Passt alles: Single-Pass. Sonst Map (Chunks à 60 % des Budgets, 2 min Überlappung, höchstens 25 % der Chunk-Tokens, damit es immer vorangeht) → Reduce; passen die Teilergebnisse nicht in ein Budget, wird hierarchisch in Gruppen von ≥ 2 Abschnitten reduziert (jede Ebene hat weniger Abschnitte, Endlosschleife ausgeschlossen). Die Konstanten stehen oben im Modul.
- Prompts: `summary_common.md` (gemeinsame Regeln) + `summary_single/map/reduce.md`, `{language}` aus `SUMMARY_LANGUAGE`. Kein Sprechername geht ins LLM, nur `@A`.
- **Code-Validierung (`ground`)**, alles mit Tests: Eintrag ohne gültige Segment-ID wird verworfen (Zähler im INFO-Log, keine Inhalte); Map zählt nur IDs des Chunks, Reduce nur IDs, die die Eingaben schon zitierten; `S12`/`[S0012]` werden normalisiert; `@Z` ohne echten Sprecher → `owner=null`; Freitext-Owner und `due` bleiben nur, wenn jedes Wort in den zitierten Segmenten gesprochen wurde (Reduce: wenn eine Eingabe dasselbe hatte).
- Persistenz: `summary`-Version = max + 1; Titel nur ersetzt, wenn er noch dem Standardtitel „Meeting TT.MM.JJJJ HH:MM“ entspricht. Fortschritt „Fasse Abschnitt n/m zusammen“, „Führe Teilergebnisse zusammen“, „Erstelle Protokoll“.
- Pipeline: `speakers` reiht `summarize` ein (nie doppelt, auch nicht nach Crash-Neustart); `summarize` setzt `done` und reiht `email` nur für **Version 1** ein, wenn `SMTP_HOST` gesetzt und `email_summary` an ist. Der `email`-Handler ist ein **Stub** bis backend09 (sonst würde der Job das Meeting auf `failed` setzen). Jeder Fehler im Job → `JobError` mit deutscher Meldung (Retry/Backoff wie gehabt).
- API: `GET /meetings/{id}/summary` (neueste Version, sonst 404 `summary_not_found`), `POST …/summary/regenerate` → 202, nur bei `status=done` (sonst 409 `not_done`, Compare-and-Set gegen Doppelklick); Ownership-Matrix ergänzt. `_status_payload` heißt jetzt `status_payload`.
- **Qualitätscheck mit echtem LLM** (`mai01`, `Qwen3.8-27B-NVFP4`, `LLM_EXTRA_BODY` mit `enable_thinking=false`, Kontext 32768): Fixture `tests/fixtures/meeting_1h_de.json` (1002 Segmente, 92 min, vier Sprecher, mit dem echten LLM aus Szenen-Vorgaben erzeugt von `gen_meeting_1h_de.py`, die Ground Truth steht in der Datei). 34k Tokens → Map→Reduce (3 Abschnitte), 185 s. Alle geplanten Beschlüsse, Aufgaben, offenen Punkte und der Folgetermin kamen korrekt; die **Revisionen** stimmen (Pilotphase drei statt fünf, Testumgebung 28. statt 21. November); die lose Preisidee wurde kein Beschluss. Jede Aussage, die ich stichprobenartig gegen die zitierten Segmente prüfte, war belegt.
- Was der Check aufgedeckt hat (und behoben ist): (1) die Reduce-Antwort wurde bei 4096 Ausgabe-Tokens abgeschnitten (viele, mehrzeilige `refs`) → Prompts verlangen kompaktes JSON, ≤ 3 `refs`, ≤ ca. 10 Themen; (2) „Ende November“ wurde zu „30. November“ präzisiert → `due`-Prüfung im Code; (3) ein vertagter Hosting-Beschluss stand bei den Beschlüssen → Prompt-Regel „vertagt = offener Punkt“.
- **2-h-Test** (Fixture doppelt, 185 min, 2004 Segmente, 68k Tokens): 5 Map-Abschnitte + Reduce, 391 s, kein Kontextfehler, alle Refs gültig. Hierarchisches Reduce ist mit dem echten LLM nicht angesprungen (die Teilergebnisse passten in ein Budget), es ist nur per Test mit kleinem `LLM_CONTEXT_TOKENS` abgedeckt.
- **Grenzen:** Das Transkript ist LLM-generiert, kein echtes Meeting (kein Versprecher/Überlappung wie bei WLK). Die Aufgabe „Testumgebung“ verlor ihre Frist, weil die Revision erst im letzten Abschnitt fiel und der Reduce keine neuen Fristen übernimmt (die Revision steht aber bei den Beschlüssen). Im Reduce gelten bekannte Fristen/Owner/Refs gruppenweit, nicht pro Eintrag (`ponytail`). Das Protokoll ist bewusst ausführlich (bis ~36 Aufgaben). Ein fehlgeschlagenes „Neu erzeugen“ setzt das Meeting nach den Versuchen auf `failed`, obwohl eine ältere Version existiert (Retry stellt es wieder her). `count_tokens` läuft im Reduce synchron im Event-Loop. Bei sehr langen Meetings `LLM_MAX_OUTPUT_TOKENS` erhöhen (z. B. 8192). Thinking-Modelle brauchen `LLM_EXTRA_BODY`, sonst bleibt die Antwort leer.
- Review (`python-reviewer`): keine CRITICAL/HIGH; behoben: doppelter `summarize`-Job nach Neustart, ungeprüfte Freitext-Owner, `int()` auf riesigen Ref-Zahlen. `ruff` und `pytest` grün (179 Tests).


---

## backend09 – PDF & Mailversand

**Status:** ✅
**Ziel:** Schön strukturiertes PDF und optionaler Versand nach Abschluss.

- [x] `templates/summary.html` + `summary.css`:
  - Print-Layout im Murmur-Look (Farben/Fonts wie Frontend)
  - Kopf, Abschnitte, Aufgaben-Tabelle
  - `@A` → Namen
  - Seitenzahlen
- [x] `app/pdf.py` (WeasyPrint), Cache unter `pdf/`, Invalidierung bei neuer Summary-Version oder Sprecher-Umbenennung
- [x] `GET /meetings/{id}/summary.pdf`
- [x] `app/mail.py` (`aiosmtplib`, STARTTLS): HTML-Mail mit Kurzfassung + PDF-Anhang; Template `mail.html`
- [x] Job `email`: nur wenn `SMTP_HOST` gesetzt und `user.email_summary`; `POST /meetings/{id}/email` manuell
- [x] Dockerfile: WeasyPrint-Systemlibs + Fonts
- [x] Tests: PDF wird erzeugt (Bytes beginnen mit `%PDF`), Mail gegen lokalen SMTP-Fake (`aiosmtpd`)

**Akzeptanz:** PDF sieht in einem Viewer sauber aus (Screenshot in „Notizen“ beschreiben); Testmail kommt an.

**Notizen:**
- `app/pdf.py`: `load_report` löst `@A` in allen Textfeldern (auch `owner`) zu Namen auf, unbenannte Sprecher heißen „Sprecher A“, unbekannte Labels bleiben stehen. Rendering mit Jinja2 (Autoescape) + WeasyPrint. Der Cache liegt unter `DATA_DIR/pdf/<id>-v<n>-<digest>.pdf`, der Digest ist ein Hash über fertiges HTML + CSS. Dadurch gibt es **keine Invalidierungs-Hooks**: Sprecher-Umbenennung, Titel, neue Version, Template-Änderung oder `PDF_INCLUDE_TRANSCRIPT` erzeugen von selbst eine neue Datei, ältere des Meetings werden gelöscht. `storage.pdf_path` bekam dafür den Parameter `digest`.
- Template `summary.html` + `summary.css`, Schriften lokal in `app/assets/fonts` (Inter 400/600, Plus Jakarta Sans 700/800, aus `@fontsource`, OFL; WOFF, Latin + Latin-Ext). Kopf mit Aurora-Balken, Wortmarke, Titel, Datum/Dauer/Protokoll-Version und Teilnehmenden als Chips in Sprecherfarben; Abschnitte Zusammenfassung, Themen, Beschlüsse (✓), Aufgaben-Tabelle (Was/Wer/Bis, Kopfzeile wiederholt sich, Zeilen brechen nicht um), Offene Punkte (?), Nächste Schritte (→); Fußzeile „Titel · Seite n von m“; optional Transkript-Anhang auf neuer Seite. Datum in der Zeitzone `TIMEZONE` (Default `Europe/Berlin`, beim Start geprüft; `tzdata` als Dependency).
- **Sichtprüfung:** Beispiel-PDF aus dem backend08-Fixture (Namen, Beispiel-Protokoll, 6 Aufgaben) mit `pypdfium2` (Dev-Dependency, statt `pdftoppm`) als PNG gerendert und angesehen: A4, 2 Seiten (mit Transkript 6), Überschriften in Plus Jakarta Sans, Fließtext Inter, Violett/Pink/Orange nur als Akzente, Tabelle bricht sauber auf Seite 2 mit wiederholter Kopfzeile, Namen statt `@A`, Umlaute korrekt. Danach keine Layout-Änderung mehr nötig.
- `app/mail.py`: `aiosmtplib`, STARTTLS wenn `SMTP_STARTTLS=true`; Port 465 wird automatisch als implizites TLS behandelt. HTML-Mail (`mail.html`, Tabellen-/Inline-Styles, mit Kurzfassung, Beschlüssen, Aufgaben) plus Text-Alternative und PDF-Anhang an die AD-Mailadresse des Owners; Betreff einzeilig (`EmailMessage` lehnt Header-Umbrüche ab, Test).
- Job `email`: Ist `SMTP_HOST` leer, fehlt die Adresse oder das Protokoll, wird nur gewarnt und der Job ist erledigt. Ein SMTP-Fehler wiederholt den Job mit Backoff. **Ein Mailproblem ändert nie den Status des fertigen Meetings** (`_fail`, `recover_interrupted`, Requeue beim Shutdown lassen das Meeting bei `email`-Jobs unberührt; vorher hätte der Stub-Wechsel auf `queued` ein fertiges Meeting hängen lassen). Mail geht weiterhin nur bei Protokoll-Version 1 und `email_summary` (backend08).
- API: `GET /meetings/{id}/summary.pdf` (cached, `Content-Disposition` mit Titel), `POST /meetings/{id}/email` → 204 **synchron**, damit der Nutzer den Fehler sieht (409 `mail_disabled` / `no_email`, 404 `summary_not_found`, 502 `mail_failed`). Ownership-Matrix ergänzt.
- Dockerfile: `libpango-1.0-0 libpangoft2-1.0-0 fontconfig fonts-dejavu-core` (Fallback-Schrift).
- Tests (`test_pdf_mail.py`): Namensersetzung, HTML-Escaping, PDF beginnt mit `%PDF`, Cache + Umbenennung, Endpoint; Mail gegen `aiosmtpd` (Empfänger, Betreff, Anhang), Fehlercodes, Job-Verhalten, Header-Injection. Die zwei PDF-Tests laufen nur mit installierten Pango-Libs und werden unter nacktem Windows übersprungen; im Docker-Image laufen sie. Stand: Windows 195 passed / 2 skipped, Docker 196 passed. `tests/test_live.py::test_snapshot_is_replayed_to_a_new_sse_client` schlägt unter Linux/Docker auch auf unverändertem `HEAD` fehl (Timeout), nicht Teil dieser Phase.
- **Offen / nicht verifiziert:** Der Versand über den echten Mailserver ist nicht getestet (manuell durch den Nutzer). Ein Mail-Client-Rendering (Outlook) wurde nicht geprüft.


---

## backend10 – Aufbewahrung, Betrieb, Feinschliff

**Status:** ✅
**Ziel:** Produktionsreifes Backend-Image.

- [x] `app/retention.py`: stündlicher Task nach architecture.md §10 (`AUDIO_RETENTION_DAYS`)
- [x] `GET /health?deep=1` prüft DB, WLK und LLM (mit Timeouts)
- [x] Fehlertexte für den User verständlich (`meeting.error` auf Deutsch, Details nur im Log)
- [x] Request-Größenlimits, Timeouts, sauberes Shutdown-Verhalten (laufende Jobs werden beim nächsten Start fortgesetzt)
- [x] OpenAPI vollständig (Response-Modelle, Tags, Beschreibungen, Fehlercodes, `BearerAuth`-Schema), damit das Frontend und externe Clients Typen generieren können
- [x] `docs/api.md`: kurze Anleitung für externe Clients (Token anlegen, Upload-Ablauf, Status-Polling/SSE, Fehlercodes) inkl. Beispielskript `scripts/upload.sh`
- [x] Backup-Hinweis + Skript `scripts/backup.sh` (sqlite `.backup` + `audio/`)
- [x] Dockerfile final (non-root User, Healthcheck), `compose.yaml` mit Caddy (`Caddyfile`), Profil `asr` für WLK aus Submodul
- [x] `compose.dev.yaml` (Backend mit Reload + Mount)

**Akzeptanz:** `cp .env.example .env && docker compose up --build` auf frischem Rechner; der komplette API-Flow (Login → Upload → Summary → PDF) per `curl` funktioniert über `https://PUBLIC_HOST`.

**Notizen:**

- `app/retention.py`: stündlicher Task (erster Lauf beim Start), löscht `audio/<id>/` von Meetings mit Status `done` **oder** `failed`, deren `finished_at` älter als `AUDIO_RETENTION_DAYS` ist, und setzt `audio_deleted_at`. `0` = nie. Bei `failed` antwortet `retry` danach mit 410 `audio_deleted` (war schon so). Tests: `test_retention_health.py`.
- `GET /health?deep=1`: DB (`SELECT 1`), WLK (`GET WLK_BASE_URL`) und LLM (`GET LLM_API_BASE/models`), je 3 s, parallel; „erreichbar“ = jede Antwort unter 500. Antwort `{"status","checks"}`, bei einem Fehler **503** `degraded`. Ohne `deep` bleibt es `{"status":"ok"}`.
- Fehlertexte: `meeting.error` war schon deutsch und generisch (Details nur im Log), keine Änderung nötig. Nicht angefasst: Sprache pro Nutzer (siehe architecture.md §14, offener Punkt).
- Limits/Shutdown: JSON-Anfragen über 1 MB → 413 `body_too_large` (ASGI-Middleware, prüft `Content-Length`; `# ponytail:` im Code) und zusätzlich im `Caddyfile`; Audio-Chunks (PUT) sind nur durch `MAX_UPLOAD_MB` pro Meeting begrenzt (war schon so). Shutdown: `stop_grace_period: 15s`, laufende Jobs werden zurückgestellt und beim Start fortgesetzt (backend05, Prozess-Kill-Test).
- OpenAPI: Security-Schemata `BearerAuth` (HTTP bearer) und `CookieAuth` über `current_user`, Beschreibung und Tag-Texte an der App, Version 1.0.0. `tests/test_openapi.py` prüft für **jede** Operation Summary, Tag, Security, 401 (bzw. 404 bei Meeting-Routen) und ein Response-Modell (Ausnahme: 204 und die Streams audio/pdf/SSE).
- `docs/api.md`, `scripts/upload.sh` (curl+jq, Single-Chunk, Polling, gibt das Protokoll aus), `scripts/backup.sh` (SQLite-`.backup` im Container, Tar mit `audio/` und `pdf/`).
- Image: non-root `murmur` (uid 10001), `HEALTHCHECK`, `/data` im Image dem Nutzer zugeordnet. Dabei einen Fehler behoben: die apt-Zeile im Dockerfile enthielt ein wörtliches `
` (backend09), die Pango-Libs wurden nie installiert. `compose.yaml`: `app` (nur `expose`), `caddy` (`Caddyfile`: TLS laut `CADDY_TLS`, `flush_interval -1` für SSE), Profil `asr` (WLK aus dem Submodul, GPU). `compose.dev.yaml`: Reload, Port 8000, `./data`.
- **Abweichung:** Kein `frontend`-Service in `compose.dev.yaml` und keine Frontend-Stage im Dockerfile, denn `frontend/` enthält noch keinen Code; kommt mit `frontend01`. Das Dockerfile bleibt dafür vorbereitet (`# ponytail:`).
- **Geprüft** (in einer Kopie außerhalb des Repos mit `.env` im Dev-Auth-Modus, echtes WLK und LLM im Firmennetz): `docker compose up` → `app` healthy, läuft als uid 10001, Caddy mit interner CA; per `curl -k` über HTTPS: Login → Token → `scripts/upload.sh` mit `tts_meeting.ogg` → Status bis `done` → Protokoll (korrekt, mit Namen und Belegen) → `summary.pdf` (200, `%PDF`) → Audio (200). Ein 3-s-Sample ohne Sprache endete wie vorgesehen mit `failed` und deutscher Meldung. `scripts/backup.sh` erzeugt ein Tar mit `murmur.db`, `audio/`, `pdf/`. Windows: Tests grün (siehe unten), `ruff check` und `ruff format --check` sauber.
- **Nicht geprüft:** das Profil `asr` (keine GPU/kein Build des WLK-Images), `compose.dev.yaml` mit Reload, Restore aus dem Backup, ein Lauf von `AUDIO_RETENTION_DAYS` im Container (nur Unit-Test), Zertifikat statt `internal` (`CADDY_TLS=/certs/…`), Caddys Größenlimit (Konfiguration übernommen, nicht mit großer Anfrage getestet).
- Bekannt: `tests/test_live.py::test_snapshot_is_replayed_to_a_new_sse_client` schlägt unter Linux/Docker schon auf `HEAD` vor dieser Phase fehl (backend09-Notiz) und wurde nicht angefasst.
