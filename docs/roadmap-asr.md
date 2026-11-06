# Roadmap ASR – eigener Transkriptionsdienst statt WhisperLiveKit

Ersetzt WhisperLiveKit (WLK) durch einen schlanken eigenen Dienst `murmur-asr` (Ordner `asr/`, eigenes Docker-Image). Er kann genau das, was Murmur heute von WLK nutzt, und erkennt auf Wunsch **mehr als 4 Sprecher**.

**Endzustand:** zwei Teile, sonst nichts: **Murmur** (App, unverändert in Bedienung und Funktion: Aufnahme, Upload, Live-Vorschau, Protokoll, PDF, Mail, API) und **murmur-asr** (eigenes Erkennungs-Backend: Transkription, Sprache, Sprecher). Kein WhisperLiveKit mehr, weder im Repo noch auf `mai`. Für Nutzer ändert sich nur, dass mehr als 4 Sprecher möglich sind, wenn `ASR_MAX_SPEAKERS` höher gesetzt ist.

Pro Session **genau eine Phase**. Nach Abschluss die Checkboxen abhaken, `Status` auf ✅ setzen und Abweichungen unter „Notizen“ festhalten.

Status-Legende: ⬜ offen · 🟨 in Arbeit · ✅ fertig

**Reihenfolge und Voraussetzungen:**
- asr01 bis asr03 ändern Murmur nicht und dürfen parallel zu integration03 laufen.
- asr04 und asr05 ändern Murmur. Sie starten erst, wenn integration03 ✅ ist oder der Nutzer es ausdrücklich freigibt.
- **`compose.mai.yml` und der WLK-Container auf `mai` (Port 9020) werden bis zur Löschfreigabe in asr05 nicht angefasst.** Der neue Dienst läuft auf `mai` als eigenes Compose-Projekt auf Port **9022**.
- **Endziel: WLK wird vollständig gelöscht**, im Repo (Submodul, Doku, Code, Tests) und auf `mai` (Container, Images, Volumes, `/root/code/WhisperLiveKit` inkl. der diart-Testreste). WLK bleibt nur bis zum Ende des Parallelbetriebs in asr05 als Rückfallebene stehen; gelöscht wird nach Freigabe durch den Nutzer.

---

## Warum

- **Sprecher:** Sortformer (WLK) hat fest 4 Kanäle. Das zweite WLK-Backend diart ist in WLK defekt (Test 6.11.2026: 2 statt 8 Sprecher, ~35 % Text, eine globale Instanz für alle Sessions; Details in [whisperlivekit.md](whisperlivekit.md#mehr-als-4-sprecher)).
- **Größe:** Das WLK-Image mit Sortformer ist 23 GB groß, fast alles davon ist das NeMo-Toolkit. Murmur nutzt von WLK nur Whisper und Diarisierung.
- **Komplexität in Murmur:** Die finale Transkription ist eigentlich ein Batch-Job. Weil WLK ein Streaming-Server ist, speist [backend/app/wlk.py](../backend/app/wlk.py) die Datei gedrosselt per WebSocket ein (4× Echtzeit, Backpressure, Stall-Timeouts) und fordert stillschweigend unvollständige Ergebnisse neu an (`_suspicious`). Ein Batch-Aufruf braucht davon nichts.
- **Qualität:** Eine Offline-Diarisierung sieht das ganze Meeting auf einmal und clustert global. Sie sollte auch bei ≤ 4 Personen und über Stunden konsistenter sein als Streaming. asr01 muss das belegen.

## Qualitätsmaßstab: mindestens WLK

WLK ist die Messlatte, in **jeder** Phase und auf **denselben** Dateien gemessen (`asr/testdata/score.py`, ab asr05 echte Meetings). murmur-asr darf in keiner Kennzahl schlechter sein; besser bei > 4 Sprechern ist das Ziel.

| Kennzahl | Hürde gegenüber WLK |
|---|---|
| Wortfehlerrate (Textqualität) | ≤ WLK |
| Textmenge / Abdeckung (nichts verschluckt) | ≥ WLK |
| Wörter beim richtigen Sprecher | ≥ WLK bei ≤ 4 Sprechern; bei 5–8 Sprechern deutlich besser |
| Erkannte Sprecheranzahl | richtig bis `ASR_MAX_SPEAKERS` |
| Erkannte Sprache (de/en/fr, auch mit stillem Anfang) | ≥ WLK, kein übersetzter Text |
| Zeitstempel der Segmente (Sprung im Audio-Player) | Abweichung zur Wahrheitsdatei ≤ WLK |
| Live: Verzögerung bis zum Text, Live-Sprecher | ≤ bzw. ≥ WLK-Live (gleiche Datei im Echtzeittakt) |

Gleiches Whisper-Modell wie WLK (`medium`), damit Unterschiede aus dem Verfahren kommen und nicht aus dem Modell. Verfehlt eine Kennzahl die Hürde: erst Verfahren und Parameter nachbessern, dann ein größeres Modell (`large-v3-turbo`) prüfen; reicht beides nicht, wird abgebrochen und WLK bleibt. Die Messwerte stehen pro Phase als Tabelle „murmur-asr vs. WLK“ in den Notizen.

## Was Murmur heute von WLK nutzt (darf nicht verloren gehen)

| Funktion | Heute | Neu |
|---|---|---|
| Finales Transkript aus der gespeicherten Datei: Segmente mit `start_s`, `end_s`, Sprecher, Text | WS `/asr`, gedrosselt | `POST /v1/transcribe`, Datei rein, NDJSON raus |
| Durchgängige Sprecher-Labels über Stunden | Sortformer, max. 4 | pyannote offline, `ASR_MAX_SPEAKERS` (Default 4, z. B. 8) |
| Spracherkennung pro Meeting (`WLK_LANGUAGE=auto`: Deutsch, Englisch, Französisch, … – jedes Meeting in *einer* Sprache) bzw. feste Sprache, `meeting.language` | WLK | faster-whisper, robuste Erkennung (siehe „Sprache“) |
| Fortschritt „Transkribiere 01:12:30 / 02:40:00“ | `ffmpeg -progress` + `lines` | Fortschrittszeilen im NDJSON |
| Live-Vorschau pro Audio-Part: feste Segmente **mit Sprecher** + vorläufiger `buffer`, `degraded` bei Ausfall | WS `/asr` | WS `/v1/live`, gleiches Nachrichtenmodell |
| Erreichbarkeit in `GET /api/health?deep=1` | `GET /` von WLK | `GET /health` |
| Selbst-Hosting im Murmur-Stack (Compose-Profil `asr`) | Build aus dem Submodul | Build aus `asr/` |
| Tests ohne echten Dienst | `tests/fake_wlk.py` | `tests/fake_asr.py` |

Nicht übernommen, weil Murmur es nicht nutzt: OpenAI-kompatibler Endpunkt, Übersetzung, andere ASR-Backends, Browser-Demo, Chrome-Extension.

## Zielbild `murmur-asr`

```
asr/
  app/            FastAPI: main.py, config.py, transcribe.py (Batch), live.py, diarize.py, models.py
  tests/          pytest mit Fake-Modellen (keine GPU nötig)
  Dockerfile      nvidia/cuda-Runtime + cuDNN, Python, ffmpeg; Modelle NICHT im Image
  compose.yaml    eigenständig (mai: `docker compose up -d` in asr/), Port 9022 → 8000
  pyproject.toml  uv; faster-whisper, pyannote.audio, fastapi, uvicorn
```

**Bausteine:** faster-whisper (Whisper über CTranslate2, GPU) · pyannote.audio (Pipeline `speaker-diarization-3.1` oder Nachfolger, Entscheidung in asr01) · ffmpeg zum Dekodieren · Silero-VAD aus faster-whisper für Live. **Kein NeMo, kein Sortformer.**

### API (intern zwischen Murmur und murmur-asr)

Nicht Teil der öffentlichen Murmur-API. Ist `ASR_API_KEY` gesetzt, verlangt jede Route `Authorization: Bearer <key>`.

- `GET /health` → `{"status": "ok", "ready": true, "model": "medium", "max_speakers": 4}`; `ready=false`, solange die Modelle laden.
- `POST /v1/transcribe?language=auto` – Body: Audio (Murmur sendet das per ffmpeg zusammengefügte Opus/WebM, 16 kHz mono) als Stream. Antwort `application/x-ndjson`, eine Zeile pro Ereignis:
  ```
  {"type":"progress","stage":"transcribe","done_s":312.4,"total_s":9600.0}
  {"type":"progress","stage":"diarize","done_s":0.0,"total_s":9600.0}
  {"type":"result","language":"de","duration_s":9600.0,"segments":[{"start_s":0.0,"end_s":4.2,"speaker":0,"text":"…"}]}
  {"type":"error","message":"…"}
  ```
  - Bricht der Client ab, bricht der Dienst den Job ab (kein Weiterrechnen ins Leere).
  - Ein Job zur Zeit auf der GPU; weitere Anfragen warten und melden `{"type":"progress","stage":"queued",…}`.
  - Das Audio liegt nur als Temp-Datei für die Dauer des Jobs vor und wird danach gelöscht.
- `WS /v1/live?language=auto` – Client sendet WebM/Opus-Bytes eines Parts (Header im ersten Frame, wie heute), leere Nachricht = Ende. Server sendet nach jeder Änderung den **vollständigen** Stand:
  ```
  {"type":"update","segments":[{"start_s":…,"end_s":…,"speaker":0,"text":"…"}],"buffer":"vorläufiger Text"}
  {"type":"done"}
  ```
  Das entspricht dem heutigen WLK-Modell (`lines` + `buffer_transcription`); `backend/app/live.py` ändert sich dadurch kaum.

### Verfahren

- **Batch:** dekodieren → faster-whisper mit Wortzeiten und VAD-Filter → pyannote-Diarisierung über die ganze Datei mit `max_speakers` → jedes Wort bekommt den Sprecher mit der größten zeitlichen Überlappung (ohne Überlappung den zeitlich nächsten) → Wörter werden zu Segmenten gruppiert: neues Segment bei Sprecherwechsel, bei Pause ≥ 1,5 s oder am Satzende, wenn das Segment ≥ 30 s lang ist (hält die Segment-Refs der Zusammenfassung handlich). Sprecher-IDs sind Ganzzahlen ab 0 in der Reihenfolge des ersten Auftretens; Murmur macht daraus weiter `A`, `B` …
- **Live:** ffmpeg dekodiert den Stream fortlaufend zu PCM → VAD schneidet Äußerungen an Sprechpausen (max. ~15 s) → jede abgeschlossene Äußerung wird transkribiert und als festes Segment gesendet; die offene Äußerung wird alle ~2 s neu transkribiert und als `buffer` gesendet → **Live-Sprecher:** Embedding pro Äußerung mit dem Embedding-Modell der pyannote-Pipeline, Online-Clustering (Kosinus-Ähnlichkeit gegen Sprecher-Mittelwerte, neuer Sprecher unter einer Schwelle, höchstens `ASR_MAX_SPEAKERS`). Die Live-Labels sind eine Vorschau; das finale Transkript wird wie heute aus der Datei neu berechnet und darf andere Labels haben.
- **Sprache:** Ziel ist, dass jedes Meeting in seiner Sprache transkribiert wird (Deutsch, Englisch, Französisch, … – alle, die Whisper kann), nicht der Wechsel innerhalb eines Meetings.
  - Nur mehrsprachige Modelle (`medium`, `large-v3`, `large-v3-turbo`), nie die `.en`-Varianten; `task` ist immer `transcribe`, nie `translate`.
  - Whisper erkennt die Sprache standardmäßig nur aus den ersten 30 s. Beginnt ein Meeting mit Stille, Rauschen oder einem kurzen „Hallo“, kann das ganze Meeting in der falschen Sprache landen (oder übersetzt werden). Deshalb: Erkennung erst nach VAD auf mehreren Sprachabschnitten (faster-whisper `language_detection_segments`/`language_detection_threshold` oder Mehrheitsentscheid über mehrere Fenster), Ergebnis mit Wahrscheinlichkeit im Log.
  - `?language=de|en|fr|…` erzwingt die Sprache (heute `WLK_LANGUAGE`, künftig `ASR_LANGUAGE`); `auto` ist Default.
  - Live: Sprache aus den ersten Äußerungen erkennen und festhalten, sobald sie sicher ist; bis dahin pro Äußerung erkennen.
  - Diarisierung (pyannote) ist sprachunabhängig.
  - Das Protokoll bleibt wie heute in `SUMMARY_LANGUAGE` (Default Deutsch), auch für ein englisches oder französisches Meeting; das LLM übersetzt dabei. Das ist bestehendes Verhalten, keine Änderung in diesem Plan.
- **GPU-Teilung:** Live hat Vorrang vor Batch (kurze Äußerungen), umgesetzt mit einer gemeinsamen Sperre um Modellaufrufe. `# ponytail:`-Kommentar mit Grenze (ein GPU-Prozess, kein Scheduling) und Upgrade-Pfad.

### Konfiguration (`asr/.env`, nur Umgebungsvariablen)

| Variable | Default | Zweck |
|---|---|---|
| `ASR_MODEL` | `medium` | faster-whisper-Modell (`large-v3`, `large-v3-turbo` bei genug GPU-Speicher) |
| `ASR_DEVICE` / `ASR_COMPUTE_TYPE` | `cuda` / `float16` | `cpu` / `int8` für Tests ohne GPU |
| `ASR_MAX_SPEAKERS` | `4` | Obergrenze für Batch und Live; `8` aktiviert die Erkennung von bis zu 8 Personen, `0` = automatisch |
| `ASR_DIARIZATION_MODEL` | Ergebnis asr01 | pyannote-Pipeline |
| `ASR_API_KEY` | – | Optional: Bearer-Key, den Murmur mitschickt |
| `HF_TOKEN` | – | Nur für den ersten Download der gated pyannote-Modelle; danach `HF_HUB_OFFLINE=1` möglich |
| `LOG_LEVEL` | `INFO` | Nie Transkriptinhalte auf INFO loggen |

Modelle liegen in einem Volume (`/models`), nicht im Image.

### Änderungen in Murmur (asr04)

- `backend/app/wlk.py` → `backend/app/asr.py`: ffmpeg-Pipe als Request-Body per `httpx`-Stream, NDJSON lesen, Fortschritt an den Worker. Drosselung, Backpressure-Logik und die Neuanforderung „verdächtiger“ Transkripte entfallen; Fehler des Dienstes sind explizit und laufen über die normalen Job-Retries (`JOB_MAX_ATTEMPTS`). Die Prüfung „kein Text → Meeting `failed` mit ‚keine Sprache erkannt‘“ bleibt.
- `backend/app/live.py`: neue URL und Nachrichtenformat, sonst unverändert (Part-Logik, `degraded`, Snapshots).
- Konfiguration: `ASR_BASE_URL`, `ASR_LANGUAGE`, `ASR_API_KEY`. `WLK_BASE_URL`/`WLK_LANGUAGE` werden als Aliase weiter gelesen, damit bestehende `.env` funktionieren.
- `GET /api/health?deep=1`: Prüfung heißt `asr` statt `wlk` (Eintrag in architecture.md §14, da öffentliches Antwortfeld).
- Frontend: keine Änderung nötig (Live-Payload bleibt gleich; Sprecherfarben wiederholen sich nach 8, Labels laufen bis `Z` und weiter).
- Gespeicherte Meetings sind nicht betroffen (Segmente liegen in der DB).

---

## asr01 – Spike: Qualität, Ressourcen, Bibliotheksstand

**Status:** ⬜
**Ziel:** Belegen, dass faster-whisper + pyannote offline mindestens so gut ist wie WLK/Sortformer und mehr als 4 Sprecher trennt, bevor Code für den Dienst entsteht. **Entscheidungspunkt:** Ergebnis schlechter → Abbruch, WLK bleibt.

- [ ] Wegwerf-Skript unter `asr/spike/` (wird in asr02 komplett gelöscht; `asr/testdata/` bleibt), ausgeführt in einem Container auf `mai`: faster-whisper `medium` + pyannote, Ausgabe im Segmentformat oben
- [ ] pyannote-Version und Pipeline festlegen (`speaker-diarization-3.1` vs. aktueller Nachfolger): Lizenz, gated/Token, Abhängigkeiten (Torch-Version, Python-Version), Sicherheitshinweise
- [ ] **Testdaten (es gibt keine echten Meeting-Aufnahmen; alles wird erzeugt, der Agent besorgt es selbst):**
  - Generator `asr/testdata/make_meeting.py`: Dialog-Skript (Sprache, Sprecher, Text) → Audio + Wahrheitsdatei (`truth.json`: Sprecher, Start, Ende, Text je Beitrag). Stimmen per **lokalem Open-Source-TTS** (z. B. Piper mit frei verfügbaren Stimmen für de/en/fr, Mehrsprecher-Modelle für viele unterscheidbare Stimmen; Stimmen werden auf `mai` oder lokal geladen, kein Cloud-TTS). Ersetzt `asr/spike/tts8.ps1` (nur 3 deutsche Windows-Stimmen, tonhöhenverschoben).
  - Realismus: Raumhall und Hintergrundrauschen (ffmpeg), unterschiedliche Lautstärken, kurze Überlappungen und Zwischenrufe („ja“, „genau“), Pausen, ein Sprecher kommt nach langer Pause wieder.
  - Szenarien: 2, 4, 6 und 8 Sprecher je auf **Deutsch, Englisch, Französisch**; je eine Datei mit 20 s Stille/Rauschen vor dem ersten Wort; eine **lange Datei (1–3 h)** aus wiederholten, gemischten Beiträgen mit wiederkehrenden Sprechern
  - echte Stimmen, so weit vorhanden: `backend/tests/fixtures/tts_meeting.ogg` (2 Sprecher, de) und `sample_speech.wav` aus dem Download-Ordner des Nutzers (29,5 s, englischer Dialog, 2 Sprecher; nicht ins Repo, Lizenz ungeklärt)
  - Audio wird nicht committet (gitignored), nur Generator und Dialog-Skripte
- [ ] Auswertung automatisch gegen `truth.json` (kein Abhören nötig): erkannte Sprecheranzahl, Anteil der Wörter beim richtigen Sprecher (beste Zuordnung Label ↔ Sprecher), Wortfehlerrate, Textabdeckung, Abweichung der Zeitstempel, erkannte Sprache – also alle Kennzahlen des Qualitätsmaßstabs. Skript `asr/testdata/score.py`, wird in asr02–asr04 weiterverwendet
- [ ] Spracherkennung: `auto` liefert bei allen Dateien die richtige Sprache und keinen übersetzten Text, auch mit stillem Anfang; Vergleich mit WLK auf denselben Dateien; Modellgröße `medium` vs. `large-v3-turbo` für Englisch/Französisch
- [ ] Vergleich gegen WLK/Sortformer (Port 9020, nur lesend benutzen) mit demselben Score: Sprecher, Wortzuordnung, Textmenge, Laufzeit, GPU-Spitze (`nvidia-smi`, neben den anderen Diensten auf `mai`), RAM
- [ ] `max_speakers` 4 vs. 8 vs. automatisch auf denselben Dateien
- [ ] Live-Machbarkeit: VAD-Äußerungen aus einer Datei, Embedding + Online-Clustering, Latenz pro Äußerung, Trefferquote der Live-Labels
- [ ] Image-Größe des Spike-Containers notieren

**Akzeptanz:** Tabelle „murmur-asr vs. WLK“ in „Notizen“; alle Hürden aus dem [Qualitätsmaßstab](#qualitätsmaßstab-mindestens-wlk) erfüllt. In den 6- und 8-Sprecher-Szenarien werden ≥ 5 Sprecher getrennt. Deutsch, Englisch und Französisch werden mit `auto` richtig erkannt, auch mit stillem Anfang. GPU-Spitze passt neben die übrigen Dienste auf `mai`. Entscheidung (weiter/abbrechen) mit Begründung in architecture.md §14.

**Notizen:**
- Ausgangslage 6.11.2026: synthetische 8-Sprecher-Datei (3 Windows-OneCore-Stimmen Hedda/Katja/Stefan, per ffmpeg `asetrate` tonhöhenverschoben, 21 Redebeiträge, 2,5 min). Sortformer: 4 Labels. diart in WLK: unbrauchbar. GPU auf `mai`: RTX 3080 mit 10 GB, ~4,5 GB belegt (WLK + anderer Dienst). **Grenze synthetischer Daten:** TTS-Stimmen sind sauberer und gleichmäßiger als echte Menschen in einem Raum. Der Spike beweist Funktion und Größenordnung, nicht die Qualität im Alltag; die prüft erst der Parallelbetrieb in asr05 mit echten Meetings, bevor WLK gelöscht wird. Ein HF-Token liegt auf `mai` in `/root/code/WhisperLiveKit/.env.diart` (vom diart-Test, kann wiederverwendet werden).

---

## asr02 – Dienst: Batch-Transkription

**Status:** ⬜
**Ziel:** `murmur-asr` mit `GET /health` und `POST /v1/transcribe` läuft als Container auf `mai:9022`.

- [ ] `asr/` mit uv-Projekt, FastAPI-App, `config.py` (einzige Konfigurationsquelle), Dockerfile, eigenständiger `compose.yaml`, `.env.example`, `asr/AGENTS.md` (Stack, Befehle, Regeln analog backend)
- [ ] Modelle laden beim Start in ein Volume, `ready` erst danach; Healthcheck im Image
- [ ] `POST /v1/transcribe`: Stream-Upload in Temp-Datei, NDJSON-Fortschritt, Ergebnis, Fehlerzeile; Abbruch bei Client-Disconnect; ein GPU-Job zur Zeit, wartende melden `queued`; Temp-Datei wird immer gelöscht
- [ ] Wort-→Sprecher-Zuordnung und Segmentbildung als reine Funktionen mit Unit-Tests (Überlappung, Lücken, Sprecherwechsel mitten im Satz, 30-s-Grenze, IDs nach erstem Auftreten)
- [ ] Spracherkennung wie unter „Sprache“ (mehrere Abschnitte nach VAD, `language` erzwingbar, nie `translate`)
- [ ] API-Tests mit Fake-Modellen (keine GPU): NDJSON-Format, `language` (auto und erzwungen), Disconnect, `ASR_API_KEY`
- [ ] `ruff check`, `ruff format --check`, `pytest` grün
- [ ] Deploy auf `mai` (eigenes Compose-Projekt, Port 9022); `curl` gegen `tts_meeting.ogg` und die 8-Sprecher-Datei; Ergebnis entspricht dem Spike
- [ ] Laufzeit und GPU-Spitze bei einer ≥ 1-h-Datei gemessen

**Akzeptanz:** Auf `mai:9022` erfüllt `POST /v1/transcribe` auf allen Testdateien den [Qualitätsmaßstab](#qualitätsmaßstab-mindestens-wlk) (Tabelle „murmur-asr vs. WLK“, mindestens so gut wie im Spike) und liefert bei `ASR_MAX_SPEAKERS=8` mehr als 4 Sprecher; WLK auf 9020 läuft unverändert weiter; Image deutlich kleiner als die 23 GB von `whisperlivekit:gpu-sortformer` (Größe notieren).

**Notizen:**

---

## asr03 – Dienst: Live-Vorschau

**Status:** ⬜
**Ziel:** `WS /v1/live` liefert eine Live-Vorschau mit Sprechern, gleichwertig zur heutigen WLK-Vorschau.

- [ ] WebSocket: Bytes eines WebM/Opus-Parts annehmen, ffmpeg-Dekodierung als Subprozess (nie Shell), leere Nachricht = Ende, danach letzte Äußerung flushen und `done`
- [ ] VAD-Äußerungen, feste Segmente + `buffer`, vollständiger Stand pro Nachricht
- [ ] Online-Sprecher-Clustering mit `ASR_MAX_SPEAKERS`; Schwellwert als benannte Konstante, im Spike kalibriert
- [ ] Live-Spracherkennung: aus den ersten Äußerungen, danach festgehalten; Test mit englischer und französischer Datei
- [ ] Vorrang Live vor Batch (gemeinsame Sperre), mehrere Live-Sessions gleichzeitig
- [ ] Sitzungsende ohne Leck: ffmpeg-Prozess, Tasks und Puffer werden bei Abbruch freigegeben
- [ ] Tests mit Fake-Modellen: Nachrichtenfolge, Flush am Ende, Abbruch mitten im Stream, Clustering-Funktion
- [ ] Manueller Test auf `mai:9022` mit einem kleinen Skript, das eine Datei in 3-s-WebM-Chunks im Echtzeittakt sendet (wie die PWA); parallel ein Batch-Job

**Akzeptanz:** Dieselben Testdateien im Echtzeittakt an WLK-Live und murmur-asr-Live: Verzögerung bis zum Text ≤ WLK, Wortfehlerrate ≤ WLK, Live-Sprecher mindestens so treffsicher (Tabelle in „Notizen“). Ein parallel laufender Batch-Job bremst die Vorschau nicht spürbar; Tests grün.

**Notizen:**

---

## asr04 – Murmur auf murmur-asr umstellen

**Status:** ⬜
**Ziel:** Murmur nutzt nur noch `murmur-asr`; alle bisherigen Funktionen bleiben erhalten.

- [ ] `backend/app/asr.py` ersetzt `wlk.py` (siehe „Änderungen in Murmur“); Worker-Fortschritt: „Transkribiere … / …“, dann „Erkenne Sprecher“; `_suspicious`/Neuanforderung entfernen, „keine Sprache erkannt“ bleibt
- [ ] `backend/app/live.py` auf `WS /v1/live` umstellen
- [ ] Konfiguration `ASR_BASE_URL`, `ASR_LANGUAGE`, `ASR_API_KEY` mit Aliasen für `WLK_*`; `.env.example` und architecture.md §12
- [ ] Health-Check `asr`; OpenAPI-Beschreibung angepasst; Eintrag in architecture.md §14
- [ ] `tests/fake_wlk.py` → `tests/fake_asr.py` (Batch + Live); alle Tests umgestellt, inkl. Worker-Kill-Test und Live-Tests; `e2e/stack.py` nutzt den neuen Fake
- [ ] architecture.md §1 (Diagramm), §5 (Transkription) und §13 neu geschrieben
- [ ] Backend-DoD grün; `npm run e2e` grün; `scripts/smoke.sh` gegen `mai:9022` grün
- [ ] Live-Aufnahme am Handy gegen `mai:9022`: Vorschau mit Sprechern, finales Protokoll

**Akzeptanz:** Upload und Live-Aufnahme laufen end-to-end gegen `murmur-asr`; ein Meeting mit > 4 Personen hat bei `ASR_MAX_SPEAKERS=8` mehr als 4 Sprecher-Labels; dieselben Testdateien einmal durch Murmur mit WLK und einmal mit murmur-asr hochgeladen: gespeichertes Transkript erfüllt den [Qualitätsmaßstab](#qualitätsmaßstab-mindestens-wlk) (prüft, dass beim Einbau nichts verloren geht); alle Prüfungen grün.

**Notizen:**

---

## asr05 – Betrieb, Doku, WLK entfernen

**Status:** ⬜
**Ziel:** Der neue Dienst ist der dokumentierte Standard; WLK ist aus dem Repo und von `mai` vollständig gelöscht.

- [ ] Compose-Profil `asr` in `compose.yaml` baut `asr/` statt des Submoduls; `docker compose --profile asr config` gültig
- [ ] Submodul `external/WhisperLiveKit` entfernen (`.gitmodules`, AGENTS.md-Regel, README-Klonhinweis `--recurse-submodules`/`core.longpaths` prüfen)
- [ ] `docs/whisperlivekit.md` durch `docs/asr.md` ersetzen: Einrichtung auf eigenem GPU-Host, HF-Token, Hardware-Empfehlung mit Messwerten aus asr01–asr03, `ASR_MAX_SPEAKERS`, Prüfen, Aktualisieren, Fehlersuche
- [ ] README, `docs/development.md`, `docs/deployment.md`, `scripts/smoke.sh`, AGENTS.md (Root und backend: „Externe Dienste“, Befehle, Testregeln) aktualisieren; `CHANGELOG.md`-Eintrag
- [ ] Produktiv-Murmur auf `mai:9022` umgestellt; eine Woche Parallelbetrieb mit echten Meetings. **Das ist der erste Test mit echten Aufnahmen:** Ein Skript schickt das gespeicherte Audio echter Meetings zusätzlich an WLK (9020) und vergleicht beide Ergebnisse (Sprecheranzahl, Textmenge, Sprache, Stichproben-Abschnitte für den Nutzer). Ohne Wahrheitsdatei entscheidet der Nutzer anhand der Stichproben (gleiche Stelle, beide Transkripte nebeneinander), ob murmur-asr mindestens so gut ist. Danach Nutzerfreigabe
- [ ] Nach Nutzerfreigabe WLK auf `mai` vollständig löschen: Container `whisperlivekit` und `whisperlivekit-diart`, Images `whisperlivekit:*`, Volumes, `/root/code/WhisperLiveKit` (inkl. `compose.mai.yml`, `compose.diart.yml`, `.env.diart` mit HF-Token – den Token vorher nach `asr/.env` übernehmen). Vorher die Befehle zeigen und auf ausdrückliches Okay warten

**Akzeptanz:** `grep -ri whisperlivekit` findet nur noch historische Einträge (architecture.md §14, CHANGELOG, Roadmap-Notizen); frischer Klon ohne Submodule startet; Nutzer hat die Umstellung freigegeben.

**Notizen:**
