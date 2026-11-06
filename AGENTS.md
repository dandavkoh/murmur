# AGENTS.md – Murmur

Leitfaden für KI-Agenten (und Menschen) in diesem Repository. Ergänzende Regeln: [backend/AGENTS.md](backend/AGENTS.md), [frontend/AGENTS.md](frontend/AGENTS.md), [asr/AGENTS.md](asr/AGENTS.md).

## Worum es geht

Murmur ist eine PWA, mit der man Meetings aufnimmt oder Audiodateien hochlädt. Das Backend transkribiert sie on-prem (eigener Dienst murmur-asr unter `asr/`), ordnet Sprecher zu und erstellt per LLM ein **faktentreues** Protokoll (Zusammenfassung, Beschlüsse, Aufgaben, offene Punkte, nächste Schritte), auf Wunsch als PDF per Mail.

**Pflichtlektüre vor jeder Phase:**
1. [docs/vision.md](docs/vision.md) – warum und für wen
2. [docs/architecture.md](docs/architecture.md) – Zielarchitektur, Datenmodell, API, Entscheidungen
3. die Roadmap der aktuellen Phase: [backend](docs/roadmap-backend.md) · [frontend](docs/roadmap-frontend.md) · [integration](docs/roadmap-integration.md) · [asr](docs/roadmap-asr.md)

## Phasen-Workflow

Der Nutzer startet Arbeit mit Sätzen wie **„starte phase backend03“**, meist mit dem passenden Prompt aus [docs/session-prompts.md](docs/session-prompts.md). Dann gilt:

1. **Genau diese Phase** umsetzen, keine Arbeit aus späteren Phasen vorziehen.
2. Prüfen, dass alle vorherigen Phasen ✅ sind. Falls nicht: Nutzer darauf hinweisen und fragen, bevor du loslegst.
3. Status der Phase auf 🟨 setzen und die Aufgabenliste abarbeiten.
4. **Definition of Done** (unten) erfüllen.
5. In der Roadmap: Checkboxen abhaken, Status ✅, unter „Notizen“ Abweichungen, offene Punkte und Erkenntnisse festhalten (kurz).
6. Ändert sich eine Architekturentscheidung: `docs/architecture.md` aktualisieren und in §14 „Entscheidungen“ eintragen.
7. Am Ende kurz zusammenfassen, was erledigt ist und was die nächste Phase ist. **Die nächste Phase nicht selbst starten.**
8. Committen nur, wenn der Nutzer es verlangt. Vorschlag für die Commit-Message: `backend03: LDAP-Auth & Ownership`.

Reihenfolge: `backend01…10` → `frontend01…09` → `integration01…04` → `asr01…05` (asr01–03 dürfen parallel zu integration03 laufen, siehe [roadmap-asr.md](docs/roadmap-asr.md)).

Ist eine Aufgabe einer Phase unmöglich oder unsinnig geworden: nicht stillschweigend weglassen, sondern in „Notizen“ begründen und dem Nutzer melden.

## Definition of Done (jede Phase)

- Akzeptanzkriterien der Phase erfüllt und **selbst geprüft** (Befehle ausgeführt, nicht nur angenommen)
- Backend: `uv run ruff check`, `uv run ruff format --check`, `uv run pytest` sind grün
- murmur-asr (falls `asr/` geändert): `uv run ruff check`, `uv run ruff format --check`, `uv run pytest` in `asr/`
- Frontend: `npm run lint`, `npm run typecheck`, `npm test`, `npm run build` sind grün; keine hartcodierten UI-Texte, `en.json` und `de.json` sind deckungsgleich
- Neue Konfiguration steht in `.env.example` **und** in architecture.md §12
- README aktualisiert, falls sich Setup oder Befehle geändert haben
- Keine Secrets im Repo, keine auskommentierten Codeblöcke, keine TODOs ohne Phasenbezug

## Projektweite Regeln

- **Einfachheit zuerst.** Keine Abstraktion ohne zweiten Anwendungsfall, keine neue Dependency für das, was ein paar Zeilen können. Bewusste Vereinfachungen mit bekannter Grenze bekommen einen Kommentar `# ponytail: <Grenze>, <Upgrade-Pfad>`.
- **Sicherheit ist nicht verhandelbar:**
  - Meetings gehören ihrem Owner. Jeder Zugriff läuft über die zentrale Ownership-Dependency, fremde IDs ergeben 404.
  - Passwörter und Tokens werden nie geloggt oder gespeichert.
- **Nichts erfinden.** Das Protokoll basiert nur auf dem Transkript. Belege (`refs`) werden im Code validiert, nicht nur per Prompt erbeten.
- **LLM-agnostisch.** LLM-Aufrufe ausschließlich über `backend/app/llm.py` (LiteLLM). Kein anbieterspezifischer Code, Anbieterwechsel nur per `.env`.
- **murmur-asr** (`asr/`) ist ein eigenständiges Projekt mit eigenem Image und eigener [AGENTS.md](asr/AGENTS.md). Murmur spricht mit ihm nur über HTTP/WS (`backend/app/asr.py`, `backend/app/live.py`), geteilten Code gibt es nicht.
- **Sprache:**
  - **Alles im Code ist Englisch:** Bezeichner, Kommentare, Docstrings, Log-Meldungen, Testnamen, API-Pfade, JSON-Felder, Fehlercodes, Commit-Messages.
  - Deutsch sind nur Texte, die Endnutzer vom Backend bekommen: `message` in API-Fehlern, `meeting.error`, Mails, PDF. Dazu kommt die Projektdoku unter `docs/` und in den Markdown-Dateien.
  - **UI-Texte im Frontend sind nie hartcodiert**, sondern laufen über i18n (Englisch und Deutsch, Details in [frontend/AGENTS.md](frontend/AGENTS.md#i18n)).
- **Die API ist ein öffentlicher Vertrag.** Die PWA ist nur ein Client unter mehreren, auch Skripte und Geräte wie ein Raspberry Pi mit Raummikrofon nutzen sie (architecture.md §8.1).
  - Keine Frontend-Sonderrouten.
  - Jede Route ist in OpenAPI beschrieben und funktioniert mit Cookie **und** Bearer-Token.
  - Breaking Changes nur mit Eintrag in architecture.md §14.
- **Konfiguration** nur über Umgebungsvariablen (`backend/app/config.py`); keine Magic Numbers verstreut im Code.
- **Daten unter `DATA_DIR`** sind Nutzerdaten: Migrationen müssen vorwärtskompatibel sein, und nichts darf ohne expliziten Pfad gelöscht werden.

## Wichtige Befehle

```bash
# Backend
cd backend && uv sync && uv run fastapi dev app/main.py   # http://localhost:8000
cd backend && uv run pytest

# Frontend
cd frontend && npm install && npm run dev                 # http://localhost:5173
cd frontend && npm run gen:api                            # Typen aus laufendem Backend

# murmur-asr (eigener Transkriptionsdienst, Tests ohne GPU)
cd asr && uv sync && uv run pytest

# Docker
docker compose up --build                                 # Produktion (mit Caddy/HTTPS)
docker compose -f compose.yaml -f compose.dev.yaml up --build   # Dev mit Reload/HMR
```

## Externe Dienste (Firmennetz)

| Dienst | URL | Hinweis |
|---|---|---|
| murmur-asr | `http://mai.manner.local:9022` | `/health`, `/v1/transcribe`, `/v1/live` (WS); Betrieb: [docs/asr.md](docs/asr.md), auf `mai` unter `/root/code/murmur-asr` |
| LLM (OpenAI-kompatibel) | `http://mai01.manner.local:8000/v1` | Modell `nvidia/Qwen3.8-27B-NVFP4`, kein API-Key |
| Active Directory | `192.168.136.2:389` | Service-Account in `.env` |

Für lokale Entwicklung ohne AD: `AUTH_MODE=dev` und `DEV_USERS=alice:alice,bob:bob`.
