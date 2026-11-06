# AGENTS.md – murmur-asr

Gilt zusätzlich zur [Root-AGENTS.md](../AGENTS.md). Plan und API: [docs/roadmap-asr.md](../docs/roadmap-asr.md).

`murmur-asr` ist Murmurs eigener Transkriptionsdienst: Audio rein, Segmente mit Sprecher und Sprache raus. Eigenständiges uv-Projekt mit eigenem Image; teilt keinen Code mit `backend/`.

## Stack

Python 3.12 · uv · FastAPI · pydantic-settings · faster-whisper (CTranslate2) · pyannote.audio 4 (`speaker-diarization-community-1`) · torch 2.8 (cu128-Wheels) · ffmpeg (Systempaket).

Die Modell-Bibliotheken liegen in der uv-Gruppe `gpu` und werden nur im Image installiert. Lokal und in den Tests gibt es weder torch noch eine GPU.

## Befehle

```bash
uv sync                                   # dev-Umgebung ohne Modelle (reicht für Tests)
uv run pytest
uv run ruff check --fix && uv run ruff format
uv add <paket>  /  uv add --group gpu <paket>  /  uv add --dev <paket>   # nie pip

# GPU-Host (mai): Dienst bauen und starten, Port 9022
docker compose up -d --build
docker compose logs -f asr

# Deployment prüfen (Testdaten erzeugt asr/testdata/make_meeting.py)
python testdata/eval.py --url http://mai.manner.local:9022 --runs 2 testdata/out/de8.ogg
uv run python testdata/live_eval.py testdata/out/de4.ogg          # Live: 3-s-WebM-Chunks im Echtzeittakt
uv run python testdata/live_eval.py --wlk testdata/out/de4.ogg    # dasselbe gegen WLK-Live (Vergleich)
```

## Struktur

```
app/
  main.py        App-Factory, Auth (optionaler Bearer-Key), GET /health, POST /v1/transcribe, WS /v1/live
  config.py      Settings – EINZIGE Quelle für Konfiguration
  transcribe.py  ffmpeg-Dekodierung, Job-Ablauf, GPU-Sperre (Live vor Batch), NDJSON-Ereignisse, Abbruch
  live.py        WS /v1/live: ffmpeg-Stream, VAD-Äußerungen, Online-Sprecher-Clustering
  segments.py    reine Funktionen: Wort→Sprecher, Segmentbildung
  models.py      echte Modelle (faster-whisper, pyannote); nur im Image importierbar
tests/           pytest mit FakeModels (conftest.py), keine GPU
testdata/        Testmeeting-Generator, score.py, eval.py (Batch) und live_eval.py (Live) prüfen ein Deployment
```

## Regeln

- **Nur was Murmur nutzt:** `GET /health`, `POST /v1/transcribe`, `WS /v1/live`. Keine weiteren Endpunkte, Backends, Übersetzung oder Optionen auf Vorrat.
- **Englisch im Code:** Bezeichner, Kommentare, Logs, Tests und Fehlermeldungen. Der Dienst hat keine Endnutzer; Murmur übersetzt Fehler für Menschen.
- **Konfiguration** nur über `app/config.py` (Umgebungsvariablen, `asr/.env`). Neue Variablen kommen auch in `.env.example` und die Tabelle in roadmap-asr.md bzw. später `docs/asr.md`.
- **Logging:** keine Transkriptinhalte auf INFO (nur Dauer, Wortzahl, Sprecherzahl, Sprache), keine Tokens oder Keys.
- **Subprozesse** (ffmpeg) nur per `asyncio.create_subprocess_exec` mit Argumentliste, **nie** über eine Shell.
- **Ein Modellaufruf zur Zeit:** alles, was Modelle aufruft, läuft in einem Thread unter `transcribe.GPU.use(live=…)`; anstehende Live-Arbeit geht vor. Ein Batch-Job hält die GPU, tritt aber in jedem `check()`/Fortschritt per `yield_to_live()` ab, solange eine Live-Session einen Schritt (`GPU.live_step()`) macht oder auf einen Aufruf wartet. Höchstens ein Batch-Job zur Zeit (`BATCH_LOCK`, sonst `queued`). Uvicorn mit genau einem Worker.
- **Abbruch:** Schließt der Client die Verbindung, endet der Job beim nächsten `check()`. Lang laufende Modellaufrufe müssen `check()` regelmäßig aufrufen. Eine Live-Session räumt in `finally` alles ab: Tasks abbrechen, ffmpeg killen und per `communicate()` (nicht `wait()`, das hängt bei ungelesenem stdout) einsammeln.
- **Audio** liegt nur während Upload und Dekodierung als Temp-Datei vor und wird in `finally` gelöscht; danach nur im Speicher des Jobs.
- **Modelle** liegen im Volume `/models`, nie im Image. pyannote-Checkpoints sind Pickles: nur aus `pyannote/*` mit gepinnter Revision laden.
- **Reine Logik** (Zuordnung, Segmente) bleibt in `segments.py` ohne Modell- oder I/O-Abhängigkeit und hat gründliche Unit-Tests.

## Tests

- Die API wird mit `FakeModels` aus `tests/conftest.py` getestet (gleiche Schnittstelle wie `app/models.py`, Beschreibung in `transcribe.py`).
- Pflicht: NDJSON-Format, Sprache (auto/erzwungen), Auth, Temp-Dateien gelöscht, Client-Disconnect bricht ab (echter uvicorn-Server), Warteschlange; Live: Nachrichtenfolge, Flush am Ende, Abbruch ohne Leck (ffmpeg, Tasks, Puffer), mehrere Sessions, Vorrang vor Batch.
- Qualität und Laufzeit der echten Modelle werden nicht in pytest geprüft, sondern mit `testdata/eval.py` gegen den laufenden Dienst; Ergebnisse in den Notizen der Roadmap.
