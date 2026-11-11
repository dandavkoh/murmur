# Zielarchitektur – Murmur

Dieses Dokument beschreibt den **Zielzustand**. Abweichungen, die sich bei der Umsetzung ergeben, werden hier nachgetragen (Abschnitt „Entscheidungen“).

## 1. Überblick

```
 ┌──────────────── Smartphone / Browser ────────────────┐
 │  PWA (React, Vite, Tailwind)                          │
 │  MediaRecorder → IndexedDB-Puffer → Chunk-Uploader    │
 │  SSE-Client für Status & Live-Transkript              │
 └───────────────▲──────────────────────┬────────────────┘
                 │ HTTPS (SSE)          │ HTTPS (REST, Chunks)
        ┌────────┴──────────────────────▼────────┐
        │  Caddy (TLS-Terminierung)              │
        └────────────────────┬───────────────────┘
                             │ HTTP
 ┌───────────────────────────▼──────────────────────────────────┐
 │  app  (ein Container, ein Prozess)                            │
 │  FastAPI ── REST-API, SSE, statisches Frontend (dist/)        │
 │     ├── Auth (LDAP/AD → Session-Cookie)                       │
 │     ├── Ingest (Chunks → /data/audio)                         │
 │     ├── Live-Bridge (Chunks → ASR-WebSocket → SSE)            │
 │     └── Worker (asyncio, DB-basierte Job-Queue)               │
 │          transcribe → speakers → summarize → email            │
 │  SQLite (/data/murmur.db)   Dateien (/data/audio/…)           │
 └───────┬──────────────────┬──────────────────┬────────────────┘
         │ WS / HTTP        │ HTTP (LiteLLM)   │ LDAP / SMTP
 ┌───────▼───────┐  ┌───────▼────────┐  ┌──────▼──────────────┐
 │ murmur-asr    │  │ LLM (OpenAI-   │  │ Active Directory,   │
 │ (separat, GPU)│  │ kompatibel,    │  │ Mailserver          │
 │ mai:9022      │  │ mai01:8000/v1) │  │                     │
 └───────────────┘  └────────────────┘  └─────────────────────┘
```

**Grundsatz:** ein Anwendungscontainer, eine Datenbankdatei und ein Datenverzeichnis. Externe Dienste (murmur-asr, LLM, AD, SMTP) werden nur über URLs angebunden.

## 2. Komponenten

### 2.1 Frontend (PWA)

- **Stack:** React 19, TypeScript, Vite, Tailwind CSS v4, `vite-plugin-pwa`, TanStack Query, React Router, Motion (`motion/react`), `i18next`/`react-i18next`, Lucide-Icons, Biome als Linter/Formatter.
- **i18n:** Alle UI-Texte sind übersetzt, zunächst Englisch (Fallback) und Deutsch, Kataloge unter `src/locales/`. API-Fehler werden über den stabilen `code` übersetzt. Backend-Freitexte (`meeting.error`, `status_detail`), Mails und PDF sind noch Deutsch.
- **API-Typen** werden aus der OpenAPI-Spezifikation des Backends generiert (`openapi-typescript`). Es gibt keine handgeschriebenen DTOs.
- **Aufnahme:** `MediaRecorder` (Opus in WebM; Safari: MP4/AAC, Fallback über `isTypeSupported`) mit `timeslice` = 3 s. Jeder Chunk landet **zuerst in IndexedDB** und wird danach hochgeladen. Erst nach Bestätigung durch den Server wird er aus IndexedDB gelöscht.
- **Schutz vor Abbruch:**
  - Screen Wake Lock API, damit das Display an bleibt
  - `beforeunload`-Warnung während der Aufnahme
  - `navigator.storage.persist()`
  - Wiederaufnahme nach Reload: Nicht hochgeladene Chunks werden nachgesendet, und die Aufnahme kann als neuer **Part** desselben Meetings fortgesetzt werden.
- **Bekannte Plattformgrenze:** Auf iOS stoppt die Aufnahme, wenn die PWA in den Hintergrund geht oder das Gerät gesperrt wird. Die App zeigt deshalb einen Hinweis („Display anlassen“) und kann sauber fortsetzen. Unter Android/Chrome läuft die Aufnahme im Vordergrund-Tab auch bei ausgeschaltetem Display weiter.
- **Status-Updates:** Server-Sent Events (`EventSource`) pro Meeting. In Listen genügt Polling über TanStack Query (`refetchInterval`, solange Jobs laufen).
- **PWA-Betrieb:**
  - Service-Worker mit `registerType: 'prompt'`: Eine neue Version wird erst nach Klick auf „Neu laden“ aktiv, nie während einer Aufnahme.
  - Die App-Hülle (alle Routen-Chunks) ist vorab gecacht. Offline oder bei unerreichbarem Backend öffnet die App trotzdem, damit eine Aufnahme starten und lokal puffern kann. Ein 401 führt weiter zum Login.
  - Code-Splitting pro Route, `de`-Katalog lazy (`en` ist Fallback und im Haupt-Bundle), Motion-Features per `LazyMotion` nachgeladen.
  - Das Backend liefert `assets/*` (Hash im Namen) mit `Cache-Control: immutable`, alles andere (`index.html`, `sw.js`, Manifest) mit `no-cache`.

### 2.2 Backend

- **Stack:** Python 3.13, uv, FastAPI, Pydantic v2 / pydantic-settings, SQLModel (SQLAlchemy 2) + Alembic, `ldap3`, `httpx`, `websockets`, `litellm`, Jinja2 + WeasyPrint (PDF), `aiosmtplib`, ffmpeg (Systempaket).
- **Ein Prozess:** Uvicorn mit genau **einem Worker**. Darin laufen die API, die Live-Bridge und der Job-Worker als asyncio-Tasks.
  - Aufwand: minimal, keine Redis/Celery-Infrastruktur.
  - Grenze: kein horizontales Skalieren. Upgrade-Pfad: Worker als eigenen Container mit demselben Image starten (`python -m app.worker`), die Job-Tabelle bleibt gleich.
- **Statisches Frontend:** FastAPI liefert `frontend/dist` unter `/` aus (SPA-Fallback auf `index.html`). Die API liegt unter `/api`.

### 2.3 Datenhaltung: SQLite statt PocketBase

**Entscheidung:** SQLite-Datei im Backend (WAL-Modus), Zugriff über SQLModel, Migrationen mit Alembic.

Begründung: Die Authentifizierung läuft ohnehin über LDAP im Backend, und die Autorisierung (nur eigene Meetings) muss das Backend selbst erzwingen. PocketBase wäre damit nur ein entfernter Datenspeicher hinter einem Admin-Token. Das bedeutet ein zusätzlicher Container, eine zweite Rechte- und Migrationswelt und ein HTTP-Hop pro Query, ohne Mehrwert. SQLite ist einfacher, transaktional, sichert sich per Dateikopie und reicht für eine einstellige Zahl gleichzeitiger Nutzer bis weit in die Hunderte.

Grenze: ein Schreiber zur Zeit. Upgrade-Pfad: Postgres über die SQLAlchemy-URL (`DATABASE_URL`). Das Modell bleibt dasselbe.

### 2.4 Dateiablage

```
/data/
  murmur.db
  audio/<meeting_id>/
    part-000.webm        # Rohdaten, Chunks in Reihenfolge angehängt (Endung aus MIME, auch bei Upload)
    part-001.webm        # weiterer Part nach Unterbrechung
    merged.m4a           # Cache für GET /audio bei mehreren Parts
  pdf/<meeting_id>-v<summary_version>.pdf   # Cache, jederzeit neu erzeugbar
```

## 3. Datenmodell

| Tabelle | Wichtige Felder | Bemerkung |
|---|---|---|
| `user` | `id`, `username` (sAMAccountName, unique, lowercase), `display_name`, `email`, `email_summary` (bool), `created_at`, `last_login_at`, `ad_checked_at` | Wird beim ersten Login angelegt bzw. aktualisiert, außerdem beim Teilen mit einem AD-Nutzer, der sich noch nie angemeldet hat (`last_login_at` bleibt dann leer) |
| `meeting` | `id` (UUID), `owner_id`, `title`, `source` (`live`\|`upload`), `status`, `status_detail`, `progress` (0–1), `error`, `duration_s`, `language`, `created_at`, `finished_at`, `audio_deleted_at`, `live_snapshot` (JSON) | **Jede** Abfrage filtert nach `owner_id` oder einer Freigabe in `meeting_share` (§8.2) |
| `meeting_share` | `meeting_id`, `user_id`, `created_at` | Lesende Freigabe eines Meetings an einen anderen Nutzer (§8.2); verschwindet mit Meeting oder Nutzer |
| `audio_part` | `meeting_id`, `idx`, `mime`, `next_seq`, `bytes`, `closed` | Ein Part = eine ununterbrochene MediaRecorder-Session oder ein Upload |
| `segment` | `meeting_id`, `idx`, `start_s`, `end_s`, `speaker` (Label `A`, `B` …), `text` | Finales Transkript |
| `speaker` | `meeting_id`, `label`, `name`, `suggested_name`, `suggestion_reason` | Mapping Label → Name |
| `summary` | `meeting_id`, `version`, `model`, `content` (JSON, s. §6), `created_at` | Neu-Generierung erzeugt eine neue Version |
| `job` | `id`, `meeting_id`, `kind` (`transcribe`\|`speakers`\|`summarize`\|`email`), `status` (`queued`\|`running`\|`done`\|`failed`), `attempts`, `error`, `run_after`, Zeitstempel | DB-basierte Queue |
| `api_token` | `id`, `user_id`, `name`, `token_hash` (SHA-256), `prefix` (erste 8 Zeichen zur Anzeige), `created_at`, `expires_at`, `last_used_at` | Persönliche API-Tokens für externe Clients (§8.1) |

### Meeting-Status

```
recording ──finish──► queued ──► transcribing ──► summarizing ──► done
    │                                │                 │
    └─ (Upload) uploading ─finish──► ┘                 └──► failed (mit error, „Erneut versuchen“)
```

`status_detail` ist ein menschenlesbarer Zusatz, z. B. „Transkribiere 01:12:30 / 02:40:00“ oder „Fasse Abschnitt 3/7 zusammen“.

## 4. API (Überblick)

Alle Routen liegen unter `/api`. Die API ist ein **öffentlicher Vertrag**: Das eigene Frontend ist nur ein Client unter mehreren (siehe §8.1). Es gibt daher keine Frontend-Sonderrouten, alles ist in OpenAPI (`/openapi.json`, `/docs`) dokumentiert.

Authentifiziert wird auf zwei Wegen, die gleichwertig sind:
- per HttpOnly-Session-Cookie (Browser/PWA)
- per `Authorization: Bearer <token>` (externe Clients)

Fremde oder unbekannte Meeting-IDs ergeben **immer 404**, nie 403, damit sich keine Existenz ableiten lässt.

| Methode & Pfad | Zweck |
|---|---|
| `GET /health` | Liveness inkl. Erreichbarkeit murmur-asr/LLM (`?deep=1`) |
| `GET /config` | Öffentliche Feature-Flags (z. B. `mail_enabled`, `max_upload_mb`, `audio_retention_days`) |
| `POST /auth/login` · `POST /auth/logout` · `GET /auth/me` | Session |
| `GET /me/settings` · `PATCH /me/settings` | z. B. `email_summary` |
| `GET /me/tokens` · `POST /me/tokens` · `DELETE /me/tokens/{id}` | API-Tokens verwalten (Klartext nur einmal in der `POST`-Antwort) |
| `GET /meetings?q=&cursor=` | Eigene und mit mir geteilte Meetings, neueste zuerst; `role` (`owner`\|`viewer`) und `owner_name` je Meeting |
| `POST /meetings` | Anlegen (`source`, `title?`, `mime`) |
| `GET/PATCH/DELETE /meetings/{id}` | Detail, Titel ändern, löschen (inkl. Audio) |
| `GET /meetings/{id}/parts/{part}` | Upload-Stand (`next_seq`), für Wiederaufnahme |
| `PUT /meetings/{id}/parts/{part}/chunks/{seq}` | Chunk anhängen (Body = Bytes), idempotent |
| `POST /meetings/{id}/finish` | Aufnahme/Upload abgeschlossen → Pipeline starten |
| `POST /meetings/{id}/retry` | Fehlgeschlagenen Job erneut einreihen |
| `GET /meetings/{id}/events` | SSE: `status`, `progress`, `live` (Live-Transkript) |
| `GET /meetings/{id}/transcript` | Segmente |
| `GET /meetings/{id}/audio` | Audio-Stream (HTTP-Range) |
| `GET/PUT /meetings/{id}/speakers` | Sprecher-Mapping lesen/setzen |
| `GET /meetings/{id}/summary` · `POST …/summary/regenerate` | Protokoll |
| `GET /meetings/{id}/summary.pdf` · `POST …/email` | PDF / Mail (erneut) senden |
| `GET/POST /meetings/{id}/shares` · `DELETE …/shares/{username}` | Freigaben auflisten, anlegen, entziehen (§8.2) |
| `GET /directory/search?q=` | AD-Namenssuche für Sprecherzuordnung und Teilen (`username`, `name`, `email`) |

**Chunk-Protokoll:**
- `seq == next_seq`: Der Server hängt den Chunk an und antwortet `200 {next_seq}`.
- `seq < next_seq`: bereits vorhanden, `200` ohne Änderung (idempotent).
- `seq > next_seq`: `409` mit `detail.next_seq` (Code `chunk_out_of_order`). Der Client sendet ab `next_seq` neu.

Datei-Uploads nutzen dasselbe Protokoll mit 5-MB-Slices. Dadurch sind große Uploads automatisch wiederaufnehmbar. Ein einfacher Client darf eine Datei bis `MAX_UPLOAD_MB` auch als einzigen Chunk (`seq=0`) senden.

**Fehlerformat** für alle Routen: `{"detail": {"code": "meeting_not_found", "message": "…"}}`. `code` ist ein stabiler englischer Bezeichner für Maschinen, `message` ein deutscher Text für Menschen.

## 5. Transkription (murmur-asr)

`murmur-asr` ist der eigene Erkennungsdienst (Ordner `asr/`, eigenes Image, faster-whisper + pyannote). Er läuft separat auf einem GPU-Host (bei uns `mai:9022`) und kann genau das, was Murmur braucht: Transkript mit Sprechern (bis `ASR_MAX_SPEAKERS`, z. B. 8) und Sprache, Fortschritt, Live-Vorschau. Betrieb, Hardware und Konfiguration: [asr.md](asr.md). Bis Phase asr04 lief hier WhisperLiveKit (Historie in §14).

Murmur nutzt drei Routen (Client: `backend/app/asr.py`, Live: `backend/app/live.py`):
- **`POST /v1/transcribe?language=…`:** Audio als Request-Body, Antwort NDJSON: `progress` (`stage` `queued`|`transcribe`|`diarize`, `done_s`, `total_s`), dann `result` (`language`, `duration_s`, `segments[]` mit `start_s`, `end_s`, `speaker` als Zahl ab 0, `text`) oder `error`.
- **`WS /v1/live?language=…`:** WebM/Opus-Bytes eines Parts, leere Nachricht = Ende; der Dienst sendet nach jeder Änderung den vollständigen Stand (`update` mit `segments` und `buffer`), dann `done`, bei Fehlern `error` und Close 1011.
- **`GET /health`:** für `GET /api/health?deep=1` (Prüfung `asr`; `ok` nur bei `ready: true`, also erst wenn die Modelle geladen sind).

Ist `ASR_API_KEY` gesetzt, schickt Murmur ihn als `Authorization: Bearer …` mit.

### Strategie

1. **Finale Transkription immer aus der gespeicherten Datei.** Die Datei auf `/data` ist die Quelle der Wahrheit. So bleiben Netzabbrüche, mehrere Parts und Uploads auf einem einzigen Pfad.
   - ffmpeg fügt alle Parts zusammen und normalisiert sie (16 kHz, mono, WebM/Opus 32 kbit/s); der Stream geht direkt als Body an `POST /v1/transcribe` (konstanter Speicherbedarf, keine Temp-Datei in Murmur).
   - Der Dienst rechnet die ganze Datei am Stück, daher sind die **Sprecher-Labels über Stunden durchgängig**. Keine Drosselung und kein Rückstau-Management mehr; bricht Murmur die Verbindung ab, bricht der Dienst den Job ab.
   - Fortschritt: „Transkribiere 00:12:30 / 02:40:00“ (bis 80 %), dann „Erkenne Sprecher“; wartet der Dienst auf die GPU, „Warte auf den Transkriptionsdienst“.
   - Fehler des Dienstes (Status ≠ 200, `error`-Zeile, Abbruch, ffmpeg-Fehler) laufen über die normalen Job-Retries (`JOB_MAX_ATTEMPTS`). Ein Ergebnis ohne Text beendet den Job mit „Im Audio wurde keine Sprache erkannt.“ (nach den Retries).
2. **Live-Vorschau** (nur `source=live`): Eingehende Chunks werden parallel an eine `WS /v1/live`-Session pro Audio-Part weitergereicht. Die Ergebnisse gehen per SSE an den Client, und ein Snapshot wird in `meeting.live_snapshot` gespeichert. Die Vorschau ist „nice to have“: Fällt sie aus, ist sie `degraded`; am Endergebnis ändert das nichts. Die Live-Sprecher sind eine Vorschau, das finale Transkript darf andere Labels haben.
3. **Optimierung (später, `REUSE_LIVE_TRANSCRIPT=true`):** Lief die Aufnahme lückenlos in **einem** Part und brach die Live-Session nie ab, wird das Live-Ergebnis direkt final übernommen. Das spart die zweite GPU-Runde. Nicht umgesetzt.

Sprecher-Labels werden auf `A`, `B`, `C` … normalisiert (Reihenfolge des ersten Auftretens), nach `Z` weiter mit `S27`, `S28` …

## 6. Zusammenfassung (LLM)

### Anbindung

- **Ausschließlich über LiteLLM** (Python-SDK, kein Proxy), gekapselt in **einer** Funktion `llm.complete_json(messages, schema)`.
  - Der Anbieter wird nur über `.env` gewählt: `LLM_MODEL`, `LLM_API_BASE`, `LLM_API_KEY`, optional `LLM_EXTRA_BODY` (JSON, wird unverändert durchgereicht, z. B. um den Thinking-Modus eines Modells abzuschalten) und `LLM_EXTRA_PARAMS` (JSON, LiteLLM-Parameter wie `reasoning_effort`; was das Modell nicht unterstützt, lässt LiteLLM weg).
  - Kein anbieterspezifischer Code.
- **Default:** `LLM_MODEL=openai/nvidia/Qwen3.8-27B-NVFP4`, `LLM_API_BASE=http://mai01.manner.local:8000/v1`.
- Weitere Beispiele: `openrouter/anthropic/claude-sonnet-…`, `anthropic/claude-…`, `gpt-…`.

### Strategie für lange Meetings: Map-Reduce mit Belegen

Das Transkript wird kompakt formatiert, eine Zeile pro Segment:

```
[S0042 00:12:03 A] Dann machen wir das so, Katie übernimmt das Angebot bis Freitag.
```

1. **Budget:** `budget = LLM_CONTEXT_TOKENS − LLM_MAX_OUTPUT_TOKENS − Prompt-Overhead`. Gezählt wird mit `litellm.token_counter`, der Schätzwert wird um 20 % erhöht (der Tokenizer ist für Nicht-OpenAI-Modelle nur eine Näherung). Die Antwort des Reduce-Schritts muss in `LLM_MAX_OUTPUT_TOKENS` passen: Die Prompts verlangen kompaktes JSON, höchstens 3 `refs` pro Eintrag und höchstens ca. 10 Themen; bei sehr langen Meetings den Wert erhöhen.
2. **Passt alles in ein Budget:** ein einziger Aufruf liefert direkt das finale JSON.
3. **Sonst Map:** An Segmentgrenzen in Chunks von ca. 60 % des Budgets schneiden, mit 2 Minuten Überlappung. Pro Chunk wird strukturiert extrahiert (`topics`, `decisions`, `tasks`, `open_points`, `next_steps`, jeweils mit `refs` = Segment-IDs).
4. **Reduce:** Alle Teilergebnisse gehen zusammen in einen Aufruf. Dort werden Einträge dedupliziert, Widersprüche aufgelöst (spätere Aussage gewinnt, z. B. ein revidierter Beschluss) und die Gesamt-Zusammenfassung geschrieben. Überschreiten die Teilergebnisse selbst das Budget, wird hierarchisch reduziert.
5. **Validierung (Code, nicht Prompt):**
   - Pydantic-Schema prüfen, bei Fehlern einmal mit Fehlermeldung erneut anfragen.
   - Einträge ohne gültige `refs` (Segment-ID existiert nicht) werden **verworfen**. Das ist die technische Absicherung von „nichts erfinden“. Im Map-Schritt gelten nur die IDs des Chunks, im Reduce nur IDs, die die zusammengeführten Eingaben schon zitiert haben.
   - `owner` muss ein echter Sprecher (`@A`) oder ein Name sein, ein erfundenes `@Z` wird `null`. `due` bleibt nur, wenn jedes Wort in den zitierten Segmenten gesprochen wurde (Reduce: wenn eine Eingabe dieselbe Frist hatte); „Ende November“ wird nie zu „30. November“.
   - `<think>…</think>`-Blöcke werden entfernt.
6. **Prompt-Regeln (Auszug):**
   - Nur Aussagen aus dem Transkript verwenden.
   - Keine Annahmen über Fristen oder Verantwortliche: Was nicht genannt wurde, ist `null`.
   - Unklares wird als offener Punkt geführt, nicht als Beschluss.
   - Sprache: `SUMMARY_LANGUAGE` (Default `de`).
   - Sprecher **nur** als `@A`, `@B` referenzieren.
7. **Sprechernamen:** Das LLM verwendet nur Platzhalter (`@A`). Frontend und PDF ersetzen sie beim Anzeigen durch die zugeordneten Namen. **Umbenennen erfordert daher keinen neuen LLM-Lauf.**
8. Prompts liegen als Dateien unter `backend/app/prompts/` und werden versioniert.
9. `temperature` niedrig (Vorgabe `0.1`, änderbar über `LLM_EXTRA_PARAMS`).

### Schema `summary.content`

```json
{
  "title": "Kurzer Titelvorschlag",
  "summary": "Markdown, 1–4 Absätze",
  "topics":      [{ "title": "…", "summary": "…", "refs": ["S0012", "S0040"] }],
  "decisions":   [{ "text": "…", "refs": ["S0042"] }],
  "tasks":       [{ "text": "…", "owner": "@B", "due": "Freitag", "refs": ["S0042"] }],
  "open_points": [{ "text": "…", "refs": ["S0101"] }],
  "next_steps":  [{ "text": "…", "refs": ["S0150"] }]
}
```

### Sprecher-Namensvorschläge

Ein eigener, kleiner LLM-Schritt (`speakers`-Job). Er bekommt pro Sprecher Beispielzitate plus Stellen, an denen Namen fallen („Danke, Steve“), und liefert `{label, suggested_name|null, reason}`. Vorschläge sind nur Vorschläge, der Nutzer bestätigt oder überschreibt sie. Die AD-Namenssuche (`/directory/search`) hilft bei der Eingabe.

## 7. Job-Pipeline

```
finish ─► transcribe ─► speakers ─► summarize ─► email (falls aktiviert & SMTP konfiguriert)
```

- Jobs liegen in der Tabelle `job`. Der Worker holt den ältesten `queued`-Job, dessen `run_after` erreicht ist.
- Parallelität: `WORKER_CONCURRENCY` (Default 1, da GPU/LLM der Engpass sind).
- **Neustart-sicher:** Beim Start werden `running`-Jobs auf `queued` zurückgesetzt, mit `attempts += 1`. Ab `JOB_MAX_ATTEMPTS` wird der Job `failed` und das Meeting zeigt einen Fehler mit „Erneut versuchen“. Die Transkription beginnt nach einem Abbruch von vorn. Das ist einfach und korrekt; Checkpointing kommt erst, wenn es wehtut.
- Retry mit Backoff (`run_after = now + 30s·2^attempts`).
- Jeder Statuswechsel aktualisiert `meeting.status/progress/status_detail` und wird über einen In-Process-Broadcaster an SSE-Abonnenten verteilt.

## 8. Authentifizierung & Autorisierung

- **Login:**
  1. Service-Bind (`LDAP_APP_DN`).
  2. Suche nach `(&(objectClass=user)(sAMAccountName=<escaped>))` unter `LDAP_SEARCH_BASE`.
  3. Bind mit der User-DN und dem eingegebenen Passwort.
  4. Optional prüfen, ob der Nutzer Mitglied von `LDAP_REQUIRED_GROUP` ist (`memberOf`, rekursiv per `LDAP_MATCHING_RULE_IN_CHAIN`).
  5. `mail` und `displayName` übernehmen.
- **Session:**
  - Signiertes JWT im Cookie `murmur_session` (HttpOnly, Secure, SameSite=Lax), Laufzeit `SESSION_MAX_AGE_HOURS`.
  - Passwörter werden **nie** gespeichert oder geloggt.
- **Dev-Modus:** `AUTH_MODE=dev` mit `DEV_USERS=alice:alice,bob:bob` für lokale Entwicklung ohne AD. Beim Start erscheint eine laute Warnung im Log. Der Modus ist in Produktion nicht vorgesehen.
- **Ownership:**
  - Zwei FastAPI-Dependencies laden Meetings, **alle** Meeting-Routen nutzen eine davon: `owned_meeting(id, user)` für alles, was ein Meeting ändert, `readable_meeting(id, user)` für lesende Routen (Owner **oder** Freigabe, §8.2).
  - Listen filtern immer nach `owner_id` bzw. einer Freigabe.
  - Tests prüfen für jede Route, dass ein fremder Nutzer 404 bekommt und ein Viewer nur die lesenden Routen erreicht.
- **Login-Bremse:** einfache In-Memory-Sperre pro Benutzername nach 5 Fehlversuchen für 5 Minuten.
- **Hinweis:** `LDAP_USE_TLS=false` auf Port 389 überträgt Passwörter im Klartext im LAN. Empfohlen wird LDAPS (636) oder StartTLS. Beides ist über `.env` konfigurierbar; der Start loggt eine Warnung, solange TLS aus ist. Stand v1.0: Der DC bietet weder LDAPS noch StartTLS an (kein DC-Zertifikat), s. §14.
- **Cookie `Secure`:** immer gesetzt, nur `AUTH_MODE=dev` auf `localhost` lässt es weg (der Host-Header kommt vom Client).
- **Logout** löscht nur das Cookie; das JWT bleibt bis `exp` gültig (kein serverseitiger Sitzungsspeicher).

### 8.1 Externe Clients & API-Tokens

Andere Tools sollen die API nutzen können, z. B. ein Raspberry Pi mit Raummikrofon, ein Diktiergerät-Sync-Skript oder ein Teams-Export-Job. Dafür gibt es **persönliche API-Tokens**:

- Ein Nutzer erstellt sie in den Einstellungen der PWA oder per `POST /me/tokens` (mit Namen, z. B. „Besprechungsraum 2“).
- Format: `mur_` + 43 Zeichen Zufall (`secrets.token_urlsafe(32)`). In der DB liegt nur der SHA-256-Hash, und der Klartext wird genau einmal angezeigt.
- Ein Token handelt **als sein Nutzer**: Meetings gehören ihm, er sieht sie in der PWA, und Mails gehen an seine Adresse. Damit gilt die Ownership-Regel unverändert, und es entsteht keine neue Rechtewelt.
- Laufzeit `API_TOKEN_MAX_DAYS` (Default 365). Tokens lassen sich jederzeit widerrufen.
- **AD-Abgleich:** Wird ein Token benutzt und liegt die letzte AD-Prüfung des Nutzers länger als 24 h zurück, prüft das Backend per Service-Bind, ob das Konto noch existiert, aktiv ist (`userAccountControl`) und in `LDAP_REQUIRED_GROUP` liegt. Andernfalls gibt es 401. So überleben Tokens das Ausscheiden eines Mitarbeiters nicht.
- `last_used_at` wird gepflegt und in der UI angezeigt.

Typischer Ablauf eines Headless-Clients (mehr braucht es nicht):

```bash
H="Authorization: Bearer $MURMUR_TOKEN"
ID=$(curl -s -H "$H" -H 'Content-Type: application/json' \
  -d '{"source":"upload","title":"Raum 2 – 14:00","mime":"audio/wav"}' \
  https://murmur.manner.local/api/meetings | jq -r .id)
curl -s -H "$H" -X PUT --data-binary @meeting.wav \
  https://murmur.manner.local/api/meetings/$ID/parts/0/chunks/0
curl -s -H "$H" -X POST https://murmur.manner.local/api/meetings/$ID/finish
# Status: GET /api/meetings/$ID pollen oder GET …/events (SSE) abonnieren
curl -s -H "$H" https://murmur.manner.local/api/meetings/$ID/summary
```

Ein Gerät, das live streamen will, nutzt dasselbe Chunk-Protokoll wie die PWA mit `source=live`.

### 8.2 Meetings teilen (lesend)

Der Owner kann ein Meeting mit anderen AD-Nutzern teilen (`SHARING_ENABLED`, Default `true`). Ein Viewer hat nur Lesezugriff:

- **Darf:** Meeting-Detail, Transkript, Sprecher-Liste (für die Namen), Protokoll, PDF, Audio (solange vorhanden), Live-Status (SSE) und `POST …/email`. Die Mail geht an **den Aufrufer**, nicht an den Owner.
- **Darf nicht:** Titel ändern, Sprecher benennen, Protokoll neu erzeugen, Wiederholen, Löschen, Audio hochladen, Freigaben sehen oder vergeben. Diese Routen bleiben auf `owned_meeting` und antworten einem Viewer mit 404.
- **Freigeben:** `POST /meetings/{id}/shares {"username": "jdoe"}` (nur Owner). Das Backend sucht den Nutzer per Service-Bind im AD (aktiv, in `LDAP_REQUIRED_GROUP`) und legt ihn bei Bedarf in `user` an. Teilen klappt also auch mit Kollegen, die Murmur noch nie geöffnet haben. Doppeltes Teilen ist idempotent.
- **Entziehen:** `DELETE /meetings/{id}/shares/{username}`. Der Owner entzieht jede Freigabe, ein Viewer kann nur sich selbst entfernen.
- **Abschalten:** Mit `SHARING_ENABLED=false` antworten die Share-Routen 409 `sharing_disabled`, und Freigaben wirken nicht mehr. Sie bleiben aber gespeichert und gelten nach dem Wiedereinschalten wieder.
- **Kennzeichnung:** `MeetingOut.role` ist `viewer` und `owner_name` gesetzt; die PWA blendet dann den Sprecher-Tab, die Titelbearbeitung, „Neu generieren“ und „Wiederholen“ aus.

Bewusst weggelassen: Schreibrechte für Viewer, Benachrichtigung beim Teilen, öffentliche Links.

Bewusst weggelassen: Webhooks/Callbacks bei Fertigstellung (Polling und SSE reichen; nachrüstbar als `callback_url` am Meeting), getrennte Service-Accounts ohne AD-Nutzer und Token-Scopes. Alle drei kommen erst, wenn ein konkreter Client sie braucht.

## 9. PDF & Mail

- **PDF:** Jinja2-HTML-Template plus CSS (Print-Layout im Murmur-Design) und WeasyPrint.
  - Inhalt: Kopf mit Titel, Datum, Dauer und Teilnehmenden, danach Zusammenfassung, Beschlüsse, Aufgaben-Tabelle (Was / Wer / Bis), offene Punkte und nächste Schritte.
  - Im Anhang optional das Transkript (`PDF_INCLUDE_TRANSCRIPT`).
- **Mail:**
  - Versand über `aiosmtplib`, HTML-Mail mit Kurzfassung und dem PDF als Anhang an die AD-Mailadresse des Owners.
  - Aktiv nur, wenn `SMTP_HOST` gesetzt **und** der Nutzer `email_summary` aktiviert hat.
  - Manuell jederzeit über „Per Mail senden“ auslösbar (`POST …/email`, synchron, Fehler gehen an den Nutzer).
  - Port 465 = implizites TLS, sonst STARTTLS laut `SMTP_STARTTLS`. Ein Mailfehler ändert nie den Status des Meetings.
- **PDF-Cache:** Dateiname enthält einen Hash über das gerenderte HTML und CSS, es gibt keine Invalidierung per Hook.

## 10. Aufbewahrung

- `AUDIO_RETENTION_DAYS` (Default 30, `0` = nie löschen): Ein stündlicher Task löscht Audiodateien abgeschlossener Meetings, deren `finished_at` älter ist, und setzt `audio_deleted_at`. Transkript und Protokoll bleiben erhalten.
- Löscht der Nutzer ein Meeting, wird alles entfernt (DB-Zeilen, Audio, PDF-Cache).
- Ein `recording`-Meeting ohne Chunk seit `STALE_RECORDING_HOURS` (Default 12) wird automatisch abgeschlossen und in die Pipeline gegeben.

## 11. Deployment

- **`Dockerfile`** (Root, Multi-Stage):
  1. `node` baut das Frontend.
  2. `python` + uv installiert das Backend, dazu ffmpeg und die WeasyPrint-Libs.
  3. Das Frontend-`dist/` wird nach `/app/static` kopiert.
- **`compose.yaml`:**
  - `app`: Port 8000 intern, Volume `murmur-data:/data`, `env_file: .env`, Healthcheck
  - `caddy`: Ports 80/443, `Caddyfile` mit `{$PUBLIC_HOST}` und `tls {$CADDY_TLS:internal}`. HTTPS ist Pflicht, weil Browser das Mikrofon nur in einem sicheren Kontext freigeben.
  - Profil `asr`: `asr` (murmur-asr), gebaut aus `asr/`, mit GPU, Konfiguration `asr/.env`, Modelle im Volume `asr-models`. Nur nötig, wenn murmur-asr nicht auf einem eigenen GPU-Host läuft ([asr.md](asr.md)).
- **`compose.dev.yaml`** (Override):
  - `app` mit gemountetem Quellcode und uvicorn `--reload`, Port 8000 direkt, Daten in `./data`
  - zusätzlich `frontend` (Vite-Devserver mit HMR), sobald das Frontend existiert (`frontend01`)
- **`compose.proxy.yaml`** (Override für einen vorhandenen TLS-Proxy, aktiviert per `COMPOSE_FILE` in `.env`): Caddy startet nicht, `app` wird auf `APP_BIND:APP_PORT` (Default `127.0.0.1:8000`) veröffentlicht. Vorlage für nginx mit denselben Headern, Limits und SSE-Einstellungen wie im Caddyfile: `deploy/nginx/`. Anleitung: [deployment.md](deployment.md).
- **Image:** läuft als unprivilegierter Nutzer `murmur` (uid 10001), `HEALTHCHECK` auf `/api/health`; `/data` gehört diesem Nutzer. `app` veröffentlicht keinen Port, nur Caddy ist von außen erreichbar.
- **Backup:** `scripts/backup.sh` sichert `murmur.db` (per SQLite-`.backup`-API im laufenden Betrieb), `audio/` und `pdf/` als Tar. `scripts/restore.sh <tar>` stoppt `app`, ersetzt die drei Teile im Volume (inkl. alter WAL-Dateien) als uid 10001 und startet `app` wieder; geht auch auf einem frischen Host.
- **Security-Header (Caddy):** HSTS, `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy` (nur Mikrofon, nur eigene Origin), COOP und eine strikte CSP (`script-src 'self'`, Inline-Styles erlaubt für Motion). `/docs` (Swagger von CDN) ist von der CSP ausgenommen.

## 12. Konfiguration (`.env`)

Die vollständige, kommentierte Vorlage ist `.env.example` und wird in `backend01` angelegt. Diese Liste ist maßgeblich:

| Variable | Default | Zweck |
|---|---|---|
| `PUBLIC_HOST` | `murmur.manner.local` | Hostname für Caddy/TLS und Links in Mails |
| `CADDY_TLS` | `internal` | `internal` (Caddy-CA) oder `/certs/cert.pem /certs/key.pem` |
| `COMPOSE_FILE` | – | Nur hinter eigenem Proxy: `compose.yaml:compose.proxy.yaml` (wird von Docker Compose gelesen, nicht von der App) |
| `APP_BIND` / `APP_PORT` | `127.0.0.1` / `8000` | Mit `compose.proxy.yaml`: Adresse und Port, auf denen `app` für den Proxy lauscht. `APP_PORT` gilt auch für `compose.dev.yaml` |
| `WEB_PORT` | `5173` | Nur `compose.dev.yaml`: Host-Port des Vite-Devservers |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | IP(s) des Reverse Proxys, dessen `X-Forwarded-For`/`-Proto` übernommen werden, damit das Log die echte Client-IP zeigt (wird von Uvicorn gelesen, nicht von der App) |
| `LOG_DRIVER` | `journald` | Docker-Log-Treiber der App in `compose.yaml`; journald überlebt das Neu-Erzeugen des Containers. Ohne journald auf dem Host: `json-file` (`compose.dev.yaml` setzt das selbst) |
| `SESSION_SECRET` | – (Pflicht) | Signatur der Session-Cookies |
| `SESSION_MAX_AGE_HOURS` | `720` | |
| `API_TOKEN_MAX_DAYS` | `365` | Maximale Laufzeit persönlicher API-Tokens |
| `DATA_DIR` | `/data` | |
| `DATABASE_URL` | `sqlite:////data/murmur.db` | |
| `LOG_LEVEL` | `INFO` | |
| `TIMEZONE` | `Europe/Berlin` | IANA-Name; Datum/Uhrzeit in PDF und Mail, ungültiger Name = Startfehler |
| `AUTH_MODE` | `ldap` | `ldap` \| `dev` |
| `DEV_USERS` | – | `user:pass,…`, nur bei `AUTH_MODE=dev` |
| `LDAP_SERVER_HOST` | `192.168.136.2` | |
| `LDAP_SERVER_PORT` | `389` | |
| `LDAP_USE_TLS` | `false` | LDAPS/StartTLS empfohlen |
| `LDAP_APP_DN` | `CN=Mai Ldap,OU=ServiceAccounts,OU=Users,OU=MyBusiness,DC=manner,DC=local` | Service-Account |
| `LDAP_APP_PASSWORD` | – | **niemals committen** |
| `LDAP_SEARCH_BASE` | `OU=Employees,OU=SBSUsers,OU=Users,OU=MyBusiness,DC=manner,DC=local` | |
| `LDAP_ATTRIBUTE_FOR_USERNAME` | `sAMAccountName` | |
| `LDAP_ATTRIBUTE_FOR_MAIL` | `mail` | |
| `LDAP_ATTRIBUTE_FOR_DISPLAY_NAME` | `displayName` | |
| `LDAP_REQUIRED_GROUP` | – | Optional: DN einer Gruppe, die Zugriff erhält |
| `ASR_BASE_URL` | `http://mai.manner.local:9022` | HTTP-Basis von murmur-asr; die Live-WS-URL wird abgeleitet. Alter Name `WLK_BASE_URL` wird weiter gelesen |
| `ASR_LANGUAGE` | `auto` | `auto` (Erkennung pro Meeting) oder fester Whisper-Sprachcode (`de`, `en`, `fr`, …). Alter Name `WLK_LANGUAGE` wird weiter gelesen |
| `ASR_API_KEY` | – | Optional: Bearer-Key, falls murmur-asr mit `ASR_API_KEY` läuft |
| `REUSE_LIVE_TRANSCRIPT` | `false` | s. §5 |
| `LLM_MODEL` | `openai/nvidia/Qwen3.8-27B-NVFP4` | LiteLLM-Modellstring |
| `LLM_API_BASE` | `http://mai01.manner.local:8000/v1` | |
| `LLM_API_KEY` | – | |
| `LLM_CONTEXT_TOKENS` | `65536` | ≤ Modell/Server; nur zusammen mit `LLM_MAX_OUTPUT_TOKENS` ändern, Verhältnis ~8:1 (65536/4096: Map-Antwort abgeschnitten, integration03) |
| `LLM_MAX_OUTPUT_TOKENS` | `8192` | Begrenzt jede Antwort; bei Thinking-Modellen zählt das Denken mit |
| `LLM_TIMEOUT_SECONDS` | `900` | Pro Aufruf |
| `LLM_EXTRA_BODY` | – | JSON, wird unverändert durchgereicht. `.env.example` setzt für Qwen3/vLLM `{"chat_template_kwargs": {"enable_thinking": false}}`: mit Thinking scheitert ein 3-h-Protokoll an leerer Antwort (integration03) |
| `LLM_EXTRA_PARAMS` | – | JSON mit weiteren LiteLLM-Parametern (z. B. `reasoning_effort`, `top_p`, `temperature`); nicht unterstützte werden verworfen (`drop_params`), Kernparameter nicht überschreibbar. Einzige Vorgabe: `temperature` 0.1, `{"temperature": null}` sendet keine |
| `SUMMARY_LANGUAGE` | `de` | |
| `WORKER_ENABLED` | `true` | `false` = Job-Worker nicht starten (Tests/Skripte) |
| `WORKER_CONCURRENCY` | `1` | |
| `JOB_MAX_ATTEMPTS` | `3` | |
| `AUDIO_RETENTION_DAYS` | `30` | `0` = nie |
| `STALE_RECORDING_HOURS` | `12` | |
| `MAX_UPLOAD_MB` | `2048` | |
| `SHARING_ENABLED` | `true` | Meetings lesend mit anderen AD-Nutzern teilen (§8.2); `false` schaltet Teilen ab, ohne Freigaben zu löschen |
| `SMTP_HOST` | – | Leer = Mail deaktiviert |
| `SMTP_PORT` | `587` | |
| `SMTP_USER` / `SMTP_PASSWORD` | – | |
| `SMTP_STARTTLS` | `true` | |
| `SMTP_FROM` | `Murmur <murmur@manner.de>` | |
| `PDF_INCLUDE_TRANSCRIPT` | `false` | |

Nur für den Vite-Devserver (Shell-Umgebung, nicht `.env`): `VITE_API_TARGET` (Default `http://localhost:8000`, Ziel des `/api`-Proxys) und `VITE_HTTPS=1` (HTTPS im LAN, Test am Handy).

## 13. Repository-Struktur (Ziel)

```
murmur/
├─ AGENTS.md  CLAUDE.md  README.md
├─ .env.example  .gitignore
├─ Dockerfile  compose.yaml  compose.dev.yaml  Caddyfile
├─ .vscode/                 # extensions, launch, tasks, settings
├─ docs/                    # vision, architecture, operations
├─ asr/                    # murmur-asr: eigener Transkriptionsdienst (eigenes Image, GPU-Host)
├─ e2e/                     # Playwright gegen Vite + Backend mit fake_asr
├─ backend/
│  ├─ AGENTS.md  pyproject.toml  uv.lock  alembic.ini
│  ├─ app/
│  │  ├─ main.py  config.py  db.py  models.py  deps.py
│  │  ├─ auth.py  storage.py  events.py  worker.py
│  │  ├─ asr.py  live.py  llm.py  summarize.py  speakers.py
│  │  ├─ pdf.py  mail.py  retention.py
│  │  ├─ routes/            # auth.py, meetings.py, me.py, directory.py, system.py
│  │  ├─ prompts/           # *.md
│  │  └─ templates/         # summary.html, summary.css, mail.html
│  ├─ migrations/
│  └─ tests/                # inkl. fake_asr.py, Audio-Fixtures
└─ frontend/
   ├─ AGENTS.md  package.json  vite.config.ts  biome.json  index.html
   ├─ public/               # Icons, Manifest-Assets
   └─ src/
      ├─ main.tsx  app.tsx  routes.tsx
      ├─ lib/               # api.ts, api-types.ts (generiert), sse.ts, format.ts
      ├─ components/ui/     # Design-System
      ├─ features/
      │  ├─ auth/  meetings/  recorder/  upload/
      │  ├─ transcript/  speakers/  summary/  settings/
      └─ styles/            # index.css (Tailwind + Tokens)
```

## 14. Entscheidungen (Log)

| Datum | Entscheidung | Grund |
|---|---|---|
| 2026-11-04 | SQLite statt PocketBase | s. §2.3 |
| 2026-11-04 | Ein Prozess, DB-basierte Job-Queue statt Celery/Redis | Betriebsaufwand; Upgrade-Pfad in §2.2 |
| 2026-11-04 | Chunk-Upload per HTTP PUT + SSE statt bidirektionalem WebSocket | Idempotent, wiederaufnehmbar, Proxy-freundlich |
| 2026-11-04 | Finale Transkription immer aus gespeicherter Datei via WLK-WS | Eine Pipeline für Live & Upload, konsistente Sprecher |
| 2026-11-04 | Map-Reduce mit Segment-Referenzen, Validierung im Code | Lange Meetings + „nichts erfinden“ |
| 2026-11-04 | Sprecher-Platzhalter `@A` im LLM-Output | Umbenennen ohne neuen LLM-Lauf |
| 2026-11-04 | API ist öffentlicher Vertrag; persönliche Bearer-Tokens zusätzlich zum Cookie | Externe Clients (z. B. Raspberry Pi im Besprechungsraum) ohne neue Rechtewelt |
| 2026-11-04 | Token-Abgleich gegen AD und Session-Cookies: AD-Abgleich höchstens alle 24 h, fail-closed (503) | Ausgeschiedene Mitarbeiter verlieren Zugriff binnen 24 h |
| 2026-11-04 | Chunk-409 liefert `next_seq` in `detail`; Parts heißen immer `part-NNN.<ext>`; Mehrfach-Parts werden zu `merged.m4a` (AAC) zusammengefügt | backend04: einheitliches Fehlerformat, eine Pfadlogik, überall abspielbar |
| 2026-11-04 | WLK-Transport: WS `/asr`, Eingabe **WebM/Opus**, Einspeisung **auf 4× Echtzeit gedrosselt**, Fortschritt aus `ffmpeg -progress`; Batch-Endpunkt nur Fallback | Spike backend05. Format: der Server dekodiert selbst (`useAudioWorklet=false`); rohes PCM und ein WAV-Stream liefern **0 Zeilen**. Qualität (11 min Zwei-Sprecher-Sprache aus den WLK-Docs per Windows-TTS, nicht repetitiv, Referenztext bekannt): Batch 85,1 % Wortabdeckung / 100 % Sprecher in 80 s (3 Läufe identisch); WS gedrosselt 84,6 % (4×, 167 s) bzw. 85,5 % (2×, 336 s) / 100 % Sprecher; die ~15 % Lücke ist TTS-Aussprache von Dateinamen/Abkürzungen, bei beiden gleich. Ungebremstes WS stirbt: Close-Code 1011, „keepalive ping timeout“ (WLKs Event-Loop ist beim Dekodieren blockiert); auch 1 h Wiederholungsaudio bei 40× lief nur durch, weil es kaum Text enthielt. WLKs eigene Rückstau-Meldung (`remaining_time_*`) bleibt unter Last bei 0 und das Ende der committeten Zeilen rückt bei Text-Leerlauf nicht vor – beides taugt allein nicht als Bremse, daher Wall-Clock-Deckel plus Rückstau-Pause. Der gemeinsam genutzte WLK-Server lieferte zeitweise auf gültige Anfragen leere oder abgeschnittene Antworten (HTTP 200 bzw. regulär beendete WS-Session; dieselbe Datei direkt danach korrekt; Batch und WS betroffen) – deshalb die Neu-Anforderung. Grenzen: nicht an einer echten Aufnahme (Hintergrund, Überlappung, Raumhall) und nicht über 11 min distinkter Sprache geprüft; 1 h Laufzeit bei 4× wären ~15 min. |
| 2026-11-04 | WLK-Zeilen: `speaker` ist int ab 1, `-2` = Pause (wird verworfen), jede Nachricht enthält **alle** committeten `lines`; Labels werden nach erstem Auftreten auf `A`, `B` … normalisiert | Spike backend05; Sprecher-Qualität der WS-Diarisierung war auf einem 33-s-Sample mit zwei Stimmen schwächer als im Batch-Endpunkt |
| 2026-11-04 | Worker: Claim per `UPDATE … RETURNING`, `running` → `queued` mit `attempts += 1` ohne Backoff beim Start, Fehler → Backoff `30 s·2^attempts`; sauberes Herunterfahren stellt den Job ohne Versuchszähler zurück; `WORKER_ENABLED` schaltet den Worker ab | backend05; Prozess-Kill-Test mit echtem uvicorn-Subprozess |
| 2026-11-04 | Live-Vorschau: eine WLK-Session pro Audio-Part, entkoppelt vom Ingest (Queue + eigener Task), Ausfall → SSE `live` mit `state: degraded`; Snapshot ≤ 1×/5 s; Stale-Erkennung über Datei-mtime | backend06: der Upload darf nie von der Vorschau abhängen; kein Chunk-Zeitstempel in der DB nötig |
| 2026-11-04 | LLM-Anbindung: nur `llm.complete_json` (LiteLLM, JSON per Prompt, kein `response_format`), ein Reparatur-Retry; Sprecher-Vorschläge nur, wenn der Name im Transkript vorkommt; Fehler im `speakers`-Job sind nicht fatal | backend07: faktentreu auch bei Sprechernamen; `LITELLM_MODE=PRODUCTION`, damit litellm keine `.env` in `os.environ` lädt |
| 2026-11-04 | Zusammenfassung: Single-Pass oder Map (60 % des Budgets, 2 min Überlappung, max. 25 % der Chunk-Tokens) → Reduce, hierarchisch in Gruppen von ≥ 2 Abschnitten; `due` und `owner` werden im Code gegen den zitierten Text geprüft; jede Version wird neu gespeichert, die Mail geht nur bei Version 1 | backend08: Qualitätscheck mit echtem LLM zeigte erfundene Präzision („Ende November“ → „30. November“) und abgeschnittene Reduce-Antworten bei 4096 Ausgabe-Tokens |
| 2026-11-04 | PDF-Cache per Inhalts-Hash statt Invalidierung; `email`-Jobs fassen den Meeting-Status nie an; manueller Versand synchron mit Fehlercodes | backend09: Sprecher-Umbenennung, Titel und Template ändern das PDF, und ein fehlgeschlagener Mailjob hätte ein fertiges Meeting auf `failed`/`queued` gesetzt |
| 2026-11-04 | Frontend ist von Anfang an i18n-fähig (`en` + `de`, i18next); API-Fehler werden im Frontend über `detail.code` übersetzt, `message` bleibt deutscher Fallback. **Offen:** `meeting.error`/`status_detail` sowie Mail und PDF sind noch deutsch; Lösung später per Fehlercodes im Meeting und einer Sprache pro Nutzer (`Accept-Language`/Profil) | Nutzerwunsch vor Start des Frontends; Rückbau später wäre teurer als Einbau |
| 2026-11-04 | Audio-Retention löscht `done` **und** `failed` Meetings; `GET /health?deep=1` antwortet 503, wenn DB/WLK/LLM fehlt; Größenlimit für Nicht-Chunk-Anfragen (1 MB) per ASGI-Middleware und Caddy; OpenAPI führt `BearerAuth` und `CookieAuth` als Security-Schemata | backend10: ein fehlgeschlagenes Meeting, dessen Audio weg ist, antwortet auf `retry` bereits mit 410 `audio_deleted`; ein Load-Balancer-Healthcheck braucht einen Statuscode statt Body-Auswertung |
| 2026-11-05 | PWA-Update per `registerType: 'prompt'` statt `autoUpdate`; Offline-Start öffnet die App ohne `/auth/me`-Antwort; `GET /config` liefert zusätzlich `audio_retention_days` (additiv, nicht breaking) | frontend09: Ein automatischer Reload könnte eine Aufnahme abbrechen; Aufnahme muss offline starten können; Settings zeigen die Aufbewahrungsdauer |
| 2026-11-05 | WLK-Server mit `--backend faster-whisper --backend-policy localagreement`, `medium`, Sortformer, `--log-level INFO` (Anleitung `docs/whisperlivekit.md`, mit asr05 gelöscht, steht in der Git-Historie). Transkript gilt zusätzlich als verdächtig, wenn die Segmente < 50 % der Dauer abdecken (statt nur „Ende des letzten Segments“) oder ein Segment ≥ 120 s mit < 1 Zeichen/s vorkommt | integration03: Mit dem WLK-Default `simulstreaming` (Modell doppelt geladen, Beam 5) lief die geteilte 10-GB-GPU laufend in `CUDA out of memory`; WLK verwarf dabei Text stillschweigend (3-h-Lauf: ~6 % Text bei lückenlosen Zeitstempeln). Mit LocalAgreement halber GPU-Speicher, 0 OOM, Ergebnisse reproduzierbar. Die alte Prüfung hatte beide Verlustmuster akzeptiert. |
| 2026-11-05 | v1.0-Härtung: Security-Header und CSP in Caddy; 1-MB-Limit gilt für alles außer dem Chunk-PUT (vorher: jeder PUT ausgenommen, also auch `PUT /speakers`) und Anfragen ohne `Content-Length` werden dort abgewiesen; `Secure`-Cookie hängt am Auth-Modus statt am Host-Header; `scripts/restore.sh` | integration04: Security-Review. Bewusst offen (LOW/MEDIUM): kein serverseitiger Logout, Login-Bremse nur pro Benutzername, Upload-Budget pro Part statt pro Meeting gesperrt |
| 2026-11-05 | LDAP bleibt vorerst ohne TLS (Port 389) | Geprüft: Der DC `192.168.136.2` beantwortet weder LDAPS (636, Verbindungsabbruch) noch StartTLS („unavailable“), es fehlt ein DC-Zertifikat. Murmur unterstützt beides (`LDAP_USE_TLS=true`, Zertifikatsprüfung `CERT_REQUIRED`); Umstellung, sobald die IT ein Zertifikat ausrollt. Bis dahin Warnung beim Start; das Risiko (Klartext-Passwörter im internen LAN) trägt der Betreiber |
| 2026-11-06 | **Geplant:** eigener Dienst `murmur-asr` (faster-whisper + pyannote, eigenes Image) ersetzt WLK; finale Transkription als Batch-HTTP (NDJSON-Fortschritt) statt gedrosseltem WS; Live-Vorschau per eigenem WS mit Online-Sprecher-Clustering; `ASR_MAX_SPEAKERS` (Default 4). Umsetzung erst nach Spike asr01 | Sortformer hat fest 4 Sprecher; diart in WLK defekt (Test: 2 statt 8 Sprecher, ~35 % Text, globale Instanz für alle Sessions); WLK-Image 23 GB (NeMo) |
| 2026-11-06 | **asr01: weiter mit murmur-asr** (vom Nutzer bestätigt). Pipeline: faster-whisper 1.2.1 `medium` (`condition_on_previous_text=False`, Silero-VAD-Default, robuste Spracherkennung) + pyannote.audio 4.0.7 `speaker-diarization-community-1` (CC-BY-4.0, gated). Image auf `python:3.12-slim` + ffmpeg, CUDA-Bibliotheken aus den torch-Wheels (Spike-Image 13 GB statt 23,3 GB auf der Platte) | Messung auf generierten de/en/fr-Meetings mit 2–8 Sprechern, gleiche Dateien wie WLK: Wort→Sprecher bei ≤ 4 Sprechern 0,97–0,99 statt 0,90–0,96, bei 6–8 Sprechern 0,81–0,99 statt 0,50–0,71 (≥ 5 Sprecher getrennt); Abdeckung und WER in 14 bzw. 15 von 16 Dateien ≥ WLK, Ausreißer innerhalb der Lauf-zu-Lauf-Streuung beider Seiten; Sprache de/en/fr immer richtig, WLK liefert über `/asr` gar keine; 2 h in 4,6 min statt 32 min. Bekannte Grenzen: zwei extrem ähnliche Stimmen (Fixture `tts_meeting.ogg`) trennt pyannote nicht, Sortformer schon; GPU im Parallelbetrieb mit WLK eng (Spitze 9,7 von 10 GB); synthetische Stimmen, Alltagsqualität erst nach der direkten Umstellung in asr05 |
| 2026-11-06 | **Kein Parallelbetrieb WLK/murmur-asr:** asr05 stellt Murmur direkt um; WLK wird gestoppt und erst nach Nutzerfreigabe gelöscht, bis dahin Rückweg (altes Murmur-Image + WLK-Container) | Entscheidung des Nutzers. Folge: Echte Aufnahmen werden nicht mehr gegen WLK verglichen, der Qualitätsnachweis gegenüber WLK beruht auf den generierten Testdaten (asr01–asr04); echte Meetings werden nach der Umstellung stichprobenartig geprüft |
| 2026-11-06 | **asr04: Murmur nutzt murmur-asr statt WLK.** Finale Transkription per `POST /v1/transcribe` (ffmpeg-Stream als Body, NDJSON-Fortschritt), Live-Vorschau per `WS /v1/live`; Drosselung, Rückstau-Logik und die Neuanforderung „verdächtiger“ Transkripte entfallen, Fehler laufen über die Job-Retries. Konfiguration `ASR_BASE_URL`/`ASR_LANGUAGE`/`ASR_API_KEY` (`WLK_BASE_URL`/`WLK_LANGUAGE` bleiben als Aliase lesbar). **Breaking im öffentlichen Antwortfeld:** `GET /api/health?deep=1` meldet die Prüfung als `checks.asr` statt `checks.wlk` | Der Dienst rechnet die Datei am Stück (durchgängige Sprecher, kein Überlastrisiko wie beim WLK-WS), daher ist die WLK-Schutzlogik überflüssig. Der Feldname folgt dem Dienst; Clients, die `checks.wlk` lesen, müssen auf `checks.asr` umstellen (Statuscode 200/503 unverändert) |
| 2026-11-06 | **asr05: WhisperLiveKit entfernt.** Submodul `external/WhisperLiveKit` und `docs/whisperlivekit.md` gelöscht (Ersatz: [asr.md](asr.md)); Compose-Profil `asr` baut `asr/` (Dienst `asr`, `ASR_BASE_URL=http://asr:8000`). Produktiv direkter Wechsel auf `mai:9022` ohne Parallelbetrieb, WLK auf `mai` erst gestoppt, nach Nutzerfreigabe gelöscht | murmur-asr ist in allen Messungen (asr01–asr04) gleichwertig oder besser und kann > 4 Sprecher; ein zweiter Dienst kostete nur GPU-Speicher und Pflege. Klonen braucht keine Submodule und kein `core.longpaths` mehr |
| 2026-11-09 | **Lesendes Teilen von Meetings** (`meeting_share`, `readable_meeting` neben `owned_meeting`, `SHARING_ENABLED`). Additiv, nicht breaking: `MeetingOut` bekommt `role`/`owner_name`, `GET /meetings` liefert auch geteilte Meetings, `DirectoryHit` bekommt `username`, `GET /config` bekommt `sharing_enabled`. `POST …/email` mailt an den Aufrufer statt an den Owner (für den Owner unverändert) | Nutzerwunsch: Protokolle mit Kollegen teilen, ohne dass diese etwas ändern können. Teilen mit jedem aktiven AD-Konto, auch ohne vorherigen Login; ein Viewer sieht die Sprechernamen, benennt aber nicht um |
