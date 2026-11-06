# Roadmap ASR – eigener Transkriptionsdienst statt WhisperLiveKit

Ersetzt WhisperLiveKit (WLK) durch einen schlanken eigenen Dienst `murmur-asr` (Ordner `asr/`, eigenes Docker-Image). Er kann genau das, was Murmur heute von WLK nutzt, und erkennt auf Wunsch **mehr als 4 Sprecher**.

**Endzustand:** zwei Teile, sonst nichts: **Murmur** (App, unverändert in Bedienung und Funktion: Aufnahme, Upload, Live-Vorschau, Protokoll, PDF, Mail, API) und **murmur-asr** (eigenes Erkennungs-Backend: Transkription, Sprache, Sprecher). Kein WhisperLiveKit mehr, weder im Repo noch auf `mai`. Für Nutzer ändert sich nur, dass mehr als 4 Sprecher möglich sind, wenn `ASR_MAX_SPEAKERS` höher gesetzt ist.

Pro Session **genau eine Phase**. Nach Abschluss die Checkboxen abhaken, `Status` auf ✅ setzen und Abweichungen unter „Notizen“ festhalten.

Status-Legende: ⬜ offen · 🟨 in Arbeit · ✅ fertig

**Reihenfolge und Voraussetzungen:**
- asr01 bis asr03 ändern Murmur nicht und dürfen parallel zu integration03 laufen.
- asr04 und asr05 ändern Murmur. Sie starten erst, wenn integration03 ✅ ist oder der Nutzer es ausdrücklich freigibt.
- **`compose.mai.yml` und der WLK-Container auf `mai` (Port 9020) werden bis zur Löschfreigabe in asr05 nicht angefasst.** Der neue Dienst läuft auf `mai` als eigenes Compose-Projekt auf Port **9022**.
- **Endziel: WLK wird vollständig gelöscht**, im Repo (Submodul, Doku, Code, Tests) und auf `mai` (Container, Images, Volumes, `/root/code/WhisperLiveKit` inkl. der diart-Testreste). **Kein Parallelbetrieb:** In asr05 wird Murmur direkt umgestellt. WLK wird dabei gestoppt, aber erst nach Freigabe durch den Nutzer gelöscht; bis dahin bleibt es als Rückweg liegen.

---

## Warum

- **Sprecher:** Sortformer (WLK) hat fest 4 Kanäle. Das zweite WLK-Backend diart ist in WLK defekt (Test 6.11.2026: 2 statt 8 Sprecher, ~35 % Text, eine globale Instanz für alle Sessions; Details in [asr.md](asr.md#herkunft)).
- **Größe:** Das WLK-Image mit Sortformer ist 23 GB groß, fast alles davon ist das NeMo-Toolkit. Murmur nutzt von WLK nur Whisper und Diarisierung.
- **Komplexität in Murmur:** Die finale Transkription ist eigentlich ein Batch-Job. Weil WLK ein Streaming-Server ist, speist [backend/app/wlk.py](../backend/app/wlk.py) die Datei gedrosselt per WebSocket ein (4× Echtzeit, Backpressure, Stall-Timeouts) und fordert stillschweigend unvollständige Ergebnisse neu an (`_suspicious`). Ein Batch-Aufruf braucht davon nichts.
- **Qualität:** Eine Offline-Diarisierung sieht das ganze Meeting auf einmal und clustert global. Sie sollte auch bei ≤ 4 Personen und über Stunden konsistenter sein als Streaming. asr01 muss das belegen.

## Qualitätsmaßstab: mindestens WLK

WLK ist die Messlatte, in **jeder** Phase und auf **denselben** Dateien gemessen (`asr/testdata/score.py` auf den generierten Testdaten aus asr01; echte Aufnahmen gibt es erst nach der direkten Umstellung in asr05, dann ohne WLK-Vergleich). murmur-asr darf in keiner Kennzahl schlechter sein; besser bei > 4 Sprechern ist das Ziel.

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
  app/            FastAPI: main.py, config.py, transcribe.py (Batch-Job), segments.py (reine Funktionen),
                  models.py (faster-whisper + pyannote); live.py ab asr03
  tests/          pytest mit Fake-Modellen (keine GPU nötig)
  testdata/       Testmeeting-Generator, score.py, eval.py (prüft ein Deployment)
  Dockerfile      python:3.12-slim + ffmpeg; CUDA-Bibliotheken aus den torch-Wheels; Modelle NICHT im Image
  compose.yaml    eigenständig (mai: `docker compose up -d` in asr/), Port 9022 → 8000
  pyproject.toml  uv; fastapi, uvicorn; Modelle in der Gruppe `gpu` (nur im Image)
```

**Bausteine:** faster-whisper (Whisper über CTranslate2, GPU) · pyannote.audio 4.x (Pipeline `speaker-diarization-community-1`, entschieden in asr01) · ffmpeg zum Dekodieren · Silero-VAD aus faster-whisper für Live. **Kein NeMo, kein Sortformer.**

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
  {"type":"error","message":"…"}   (danach schließt der Server mit 1011; Murmur: Vorschau `degraded`)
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
| `ASR_DIARIZATION_MODEL` | `pyannote/speaker-diarization-community-1` | pyannote-Pipeline (asr01, pyannote.audio 4.x) |
| `ASR_DIARIZATION_REVISION` | `3533c8cf…` | gepinnte Revision der Pipeline (Checkpoints sind Pickles) |
| `ASR_MODELS_DIR` | `/models` | Modell-Volume |
| `ASR_API_KEY` | – | Optional: Bearer-Key, den Murmur mitschickt |
| `HF_TOKEN` | – | Nur für den ersten Download der gated pyannote-Modelle; danach `HF_HUB_OFFLINE=1` möglich |
| `LOG_LEVEL` | `INFO` | Nie Transkriptinhalte auf INFO loggen |

Modelle liegen in einem Volume (`/models`), nicht im Image.

### Hugging Face: was freigeschaltet werden muss

> **Stand asr05:** Maßgeblich ist [asr.md](asr.md#hugging-face-token-und-freischaltung). Nötig ist nur `speaker-diarization-community-1`; es enthält Segmentierung, Embedding und PLDA selbst. Die unten genannten `wespeaker-voxceleb-resnet34-LM` und `segmentation-3.0` lädt der Dienst nicht. Dieser Abschnitt ist der Planungsstand.

Die pyannote-Modelle sind „gated“: frei nutzbar, aber erst nach Zustimmung zu den Bedingungen auf Hugging Face (HF). Das muss ein Mensch mit seinem HF-Account einmalig im Browser tun; ein Agent darf das nicht.

1. HF-Account anlegen bzw. einloggen (bei uns: `ddk-m`).
2. Mit diesem Account auf jeder Modellseite die Bedingungen akzeptieren („Agree and access repository“):
   - [pyannote/speaker-diarization-community-1](https://huggingface.co/pyannote/speaker-diarization-community-1) – **Pflicht** (Batch-Diarisierung, Lizenz CC-BY-4.0). Freigeschaltet am 6.11.2026.
   - [pyannote/wespeaker-voxceleb-resnet34-LM](https://huggingface.co/pyannote/wespeaker-voxceleb-resnet34-LM) – Embedding-Modell für die Live-Sprecher (asr03). War bereits freigeschaltet.
   - [pyannote/segmentation-3.0](https://huggingface.co/pyannote/segmentation-3.0) – nur nötig, falls je auf `speaker-diarization-3.1` zurückgegangen wird. War bereits freigeschaltet.
3. Unter [hf.co/settings/tokens](https://huggingface.co/settings/tokens) einen Token vom Typ **Read** erzeugen (bei Fine-grained: „Read access to contents of all public gated repos you can access“).
4. Token als `HF_TOKEN` in `asr/.env` auf dem GPU-Host eintragen (nie ins Repo, nie loggen). Heute liegt er auf `mai` in `/root/code/WhisperLiveKit/.env.diart`; vor dem Löschen von WLK (asr05) nach `asr/.env` übernehmen.
5. Erster Start lädt die Modelle ins Volume `/models`. Danach kann `HF_HUB_OFFLINE=1` gesetzt und der Token entfernt werden.

Prüfen, ob der Token Zugriff hat: `GatedRepoError … not in the authorized list` beim ersten Start heißt: Schritt 2 fehlt für dieses Modell bzw. den Account des Tokens.

Ohne Freischaltung: faster-whisper-Modelle (Systran, MIT) und Piper-Stimmen (Testdaten) sind nicht gated.

### Änderungen in Murmur (asr04)

- `backend/app/wlk.py` → `backend/app/asr.py`: ffmpeg-Pipe als Request-Body per `httpx`-Stream, NDJSON lesen, Fortschritt an den Worker. Drosselung, Backpressure-Logik und die Neuanforderung „verdächtiger“ Transkripte entfallen; Fehler des Dienstes sind explizit und laufen über die normalen Job-Retries (`JOB_MAX_ATTEMPTS`). Die Prüfung „kein Text → Meeting `failed` mit ‚keine Sprache erkannt‘“ bleibt.
- `backend/app/live.py`: neue URL und Nachrichtenformat, sonst unverändert (Part-Logik, `degraded`, Snapshots).
- Konfiguration: `ASR_BASE_URL`, `ASR_LANGUAGE`, `ASR_API_KEY`. `WLK_BASE_URL`/`WLK_LANGUAGE` werden als Aliase weiter gelesen, damit bestehende `.env` funktionieren.
- `GET /api/health?deep=1`: Prüfung heißt `asr` statt `wlk` (Eintrag in architecture.md §14, da öffentliches Antwortfeld).
- Frontend: keine Änderung nötig (Live-Payload bleibt gleich; Sprecherfarben wiederholen sich nach 8, Labels laufen bis `Z` und weiter).
- Gespeicherte Meetings sind nicht betroffen (Segmente liegen in der DB).

---

## asr01 – Spike: Qualität, Ressourcen, Bibliotheksstand

**Status:** ✅
**Ziel:** Belegen, dass faster-whisper + pyannote offline mindestens so gut ist wie WLK/Sortformer und mehr als 4 Sprecher trennt, bevor Code für den Dienst entsteht. **Entscheidungspunkt:** Ergebnis schlechter → Abbruch, WLK bleibt.

- [x] Wegwerf-Skript unter `asr/spike/` (wird in asr02 komplett gelöscht; `asr/testdata/` bleibt), ausgeführt in einem Container auf `mai`: faster-whisper `medium` + pyannote, Ausgabe im Segmentformat oben
- [x] pyannote-Version und Pipeline festlegen (`speaker-diarization-3.1` vs. aktueller Nachfolger): Lizenz, gated/Token, Abhängigkeiten (Torch-Version, Python-Version), Sicherheitshinweise
- [x] **Testdaten (es gibt keine echten Meeting-Aufnahmen; alles wird erzeugt, der Agent besorgt es selbst):**
  - Generator `asr/testdata/make_meeting.py`: Dialog-Skript (Sprache, Sprecher, Text) → Audio + Wahrheitsdatei (`truth.json`: Sprecher, Start, Ende, Text je Beitrag). Stimmen per **lokalem Open-Source-TTS** (z. B. Piper mit frei verfügbaren Stimmen für de/en/fr, Mehrsprecher-Modelle für viele unterscheidbare Stimmen; Stimmen werden auf `mai` oder lokal geladen, kein Cloud-TTS). Ersetzt `asr/spike/tts8.ps1` (nur 3 deutsche Windows-Stimmen, tonhöhenverschoben).
  - Realismus: Raumhall und Hintergrundrauschen (ffmpeg), unterschiedliche Lautstärken, kurze Überlappungen und Zwischenrufe („ja“, „genau“), Pausen, ein Sprecher kommt nach langer Pause wieder.
  - Szenarien: 2, 4, 6 und 8 Sprecher je auf **Deutsch, Englisch, Französisch**; je eine Datei mit 20 s Stille/Rauschen vor dem ersten Wort; eine **lange Datei (1–3 h)** aus wiederholten, gemischten Beiträgen mit wiederkehrenden Sprechern
  - echte Stimmen, so weit vorhanden: `backend/tests/fixtures/tts_meeting.ogg` (2 Sprecher, **englisch**, nicht deutsch wie zuerst angenommen) und `sample_speech.wav` aus dem Download-Ordner des Nutzers (29,5 s, englischer Dialog, 2 Sprecher; nicht ins Repo, Lizenz ungeklärt)
  - Audio wird nicht committet (gitignored), nur Generator und Dialog-Skripte
- [x] Auswertung automatisch gegen `truth.json` (kein Abhören nötig): erkannte Sprecheranzahl, Anteil der Wörter beim richtigen Sprecher (beste Zuordnung Label ↔ Sprecher), Wortfehlerrate, Textabdeckung, Abweichung der Zeitstempel, erkannte Sprache – also alle Kennzahlen des Qualitätsmaßstabs. Skript `asr/testdata/score.py`, wird in asr02–asr04 weiterverwendet
- [x] Spracherkennung: `auto` liefert bei allen Dateien die richtige Sprache und keinen übersetzten Text, auch mit stillem Anfang; Vergleich mit WLK auf denselben Dateien; Modellgröße `medium` vs. `large-v3-turbo` für Englisch/Französisch
- [x] Vergleich gegen WLK/Sortformer (Port 9020, nur lesend benutzen) mit demselben Score: Sprecher, Wortzuordnung, Textmenge, Laufzeit, GPU-Spitze (`nvidia-smi`, neben den anderen Diensten auf `mai`), RAM
- [x] `max_speakers` 4 vs. 8 vs. automatisch auf denselben Dateien
- [x] Live-Machbarkeit: VAD-Äußerungen aus einer Datei, Embedding + Online-Clustering, Latenz pro Äußerung, Trefferquote der Live-Labels
- [x] Image-Größe des Spike-Containers notieren

**Akzeptanz:** Tabelle „murmur-asr vs. WLK“ in „Notizen“; alle Hürden aus dem [Qualitätsmaßstab](#qualitätsmaßstab-mindestens-wlk) erfüllt. In den 6- und 8-Sprecher-Szenarien werden ≥ 5 Sprecher getrennt. Deutsch, Englisch und Französisch werden mit `auto` richtig erkannt, auch mit stillem Anfang. GPU-Spitze passt neben die übrigen Dienste auf `mai`. Entscheidung (weiter/abbrechen) mit Begründung in architecture.md §14.

**Notizen:**
- Ausgangslage 6.11.2026: synthetische 8-Sprecher-Datei (3 Windows-OneCore-Stimmen Hedda/Katja/Stefan, per ffmpeg `asetrate` tonhöhenverschoben, 21 Redebeiträge, 2,5 min). Sortformer: 4 Labels. diart in WLK: unbrauchbar. GPU auf `mai`: RTX 3080 mit 10 GB, ~4,5 GB belegt (WLK + anderer Dienst). **Grenze synthetischer Daten:** TTS-Stimmen sind sauberer und gleichmäßiger als echte Menschen in einem Raum. Der Spike beweist Funktion und Größenordnung, nicht die Qualität im Alltag; die zeigt sich erst mit echten Meetings nach der direkten Umstellung in asr05 (Plan geändert am 6.11.2026: kein Parallelbetrieb). Ein HF-Token liegt auf `mai` in `/root/code/WhisperLiveKit/.env.diart` (vom diart-Test, kann wiederverwendet werden).

**Ergebnis 6.11.2026 – Entscheidung: weiter** (vom Nutzer bestätigt):

*Bibliotheken und Pipeline:*
- **pyannote.audio 4.0.7** (Juni 2026) mit **`pyannote/speaker-diarization-community-1`**:
  - Lizenz CC-BY-4.0, gated (Freischaltung siehe [Hugging Face](#hugging-face-was-freigeschaltet-werden-muss)).
  - Laut Modellkarte auf den meisten Benchmarks besser als `3.1` (z. B. AMI 18,8 → 17,0 % DER).
  - Python ≥ 3.10, torch/torchaudio ≥ 2.8, torchcodec ≥ 0.7. Der Spike übergibt das Audio als Waveform; torchcodec dekodiert also nichts.
  - `3.1` ist für pyannote 3.x gebaut und für unseren Token nicht freigeschaltet. `precision-2` ist ein kommerzieller Cloud-Dienst und scheidet aus (on-prem).
  - Sicherheit: Die Checkpoints werden per torch (Pickle) geladen. Deshalb nur aus den `pyannote/*`-Repos laden, in asr02 die Revision pinnen und nach dem ersten Download `HF_HUB_OFFLINE=1` setzen.
- **faster-whisper 1.2.1**:
  - ctranslate2 4.x braucht cuBLAS 12 und cuDNN 9. Beide liefern die torch-Wheels (cu128) schon mit, es braucht nur `LD_LIBRARY_PATH`. Damit genügt `python:3.12-slim` + ffmpeg, kein NVIDIA-Basis-Image.
  - Host: Treiber 580 / CUDA 13, passt.
- **Spike-Image `murmur-asr-spike:asr01`: 13 GB auf der Platte, 4,5 GB komprimiert** (WLK mit Sortformer: 23,3 bzw. 8,4 GB). Fast alles davon sind die CUDA-Bibliotheken der torch-Wheels; die Modelle liegen im Volume (3,7 GB).

*Testdaten:*
- Stimmen von Piper 1.3.0: `de_DE-thorsten` + `de_DE-mls`, `en_US-libritts_r`, `fr_FR-siwis`/`-mls`/`-upmc`.
- **Beliebige Sprecher-IDs der Mehrsprecher-Modelle klingen oft gleich:** Der erste 2-Sprecher-Versuch wurde als 1 Sprecher erkannt. Deshalb wählt `asr/spike/voices.py` die 8 Stimmen je Sprache nach Embedding-Abstand aus (maximale Kosinus-Ähnlichkeit 0,35–0,39).
- Kleinere Abweichungen von `voices.json`: `fr_FR-tom` hat 44,1 kHz (nicht verwendet), `libritts_r` hat 904 statt 2306 Sprecher.
- 15 Dateien à 2–3 min, eine 2-h-Datei (`de6_long`, 1504 Beiträge, ein Sprecher fehlt in der mittleren Hälfte).

*murmur-asr vs. WLK:*
- `asr` = faster-whisper `medium` + community-1. `asr4`/`asr8` = `max_speakers` 4/8; `auto` ergab in allen Dateien dasselbe wie 8.
- WLK = Murmurs eigener Client `app/wlk.py` gegen `mai:9020`.
- Abdeckung = Anteil der Wahrheits-Wörter, die im Transkript vorkommen. Sprung = Abstand eines Segmentanfangs zum nächsten echten Beitragsanfang.
- Ø = Mittel aus mehreren WLK-Läufen derselben Datei.

| Datei (Sprecher) | Sprecher WLK / asr4 / asr8 | Abdeckung WLK / asr | WER WLK / asr | Wort→Sprecher WLK / asr4 / asr8 | Sprung ins Audio Median (p90) WLK / asr | Laufzeit WLK / asr |
|---|---|---|---|---|---|---|
| de2 (2) | 3 / 2 / 2 | 0.829 / 0.824 | 0.201 / 0.181 | 0.91 / 0.99 / 0.99 | 0.36 (1.11) / 0.12 (0.56) s | 47 / 7 s |
| de4 (4) | 4 / 4 / 4 | 0.873 / 0.882 | 0.142 / 0.120 | 0.95 / 0.99 / 0.99 | 0.19 (0.55) / 0.12 (0.76) s | 48 / 7 s |
| de4_silence (4) | 4 / 4 / 4 | 0.860 / 0.890 | 0.142 / 0.115 | 0.94 / 0.99 / 0.99 | 0.22 (0.52) / 0.11 (0.75) s | 54 / 7 s |
| de6 (6) | 4 / 4 / 6 | 0.822 (Ø 2) / 0.847 | 0.191 (Ø 2) / 0.161 | 0.66 / 0.81 / 0.99 | 0.21 (3.8) / 0.15 (0.59) s | 52 / 7 s |
| de8 (8) | 4 / 4 / 8 | 0.831 / 0.864 | 0.181 / 0.149 | 0.57 / 0.57 / 0.97 | 0.44 (1.67) / 0.24 (0.83) s | 48 / 11 s |
| en2 (2) | 2 / 2 / 2 | 0.961 / 0.974 | 0.042 / 0.028 | 0.96 / 0.98 / 0.98 | 0.12 (0.24) / 0.13 (0.37) s | 33 / 5 s |
| en4 (4) | 4 / 4 / 4 | 0.949 / 0.958 | 0.051 / 0.044 | 0.95 / 0.98 / 0.98 | 0.15 (0.33) / 0.14 (0.32) s | 33 / 5 s |
| en4_silence (4) | 4 / 4 / 4 | 0.968 (Ø 2) / 0.972 | 0.035 (Ø 2) / 0.030 | 0.95 / 0.98 / 0.98 | 0.15 (0.31) / 0.09 (0.31) s | 39 / 5 s |
| en6 (6) | 4 / 4 / 5 | 0.965 / 0.967 | 0.044 / 0.033 | 0.71 / 0.79 / 0.81 | 0.19 (1.32) / 0.1 (0.33) s | 32 / 5 s |
| en8 (8) | 4 / 4 / 7 | 0.961 / 0.952 | 0.041 / 0.051 | 0.50 / 0.63 / 0.86 | 0.26 (1.82) / 0.12 (0.57) s | 33 / 5 s |
| fr2 (2) | 2 / 2 / 2 | 0.879 (Ø 2) / 0.885 | 0.162 (Ø 2) / 0.142 | 0.95 / 0.97 / 0.97 | 0.17 (0.99) / 0.18 (0.92) s | 58 / 7 s |
| fr4 (4) | 4 / 4 / 4 | 0.855 / 0.884 | 0.175 / 0.138 | 0.90 / 0.97 / 0.97 | 0.24 (0.98) / 0.15 (0.66) s | 52 / 7 s |
| fr4_silence (4) | 4 / 4 / 4 | 0.838 / 0.886 | 0.191 / 0.127 | 0.93 / 0.97 / 0.97 | 0.21 (1.66) / 0.16 (0.62) s | 91 / 12 s |
| fr6 (6) | 4 / 4 / 6 | 0.851 / 0.893 | 0.182 / 0.153 | 0.69 / 0.76 / 0.96 | 0.26 (2.42) / 0.16 (0.94) s | 52 / 11 s |
| fr8 (8) | 4 / 4 / 8 | 0.776 (Ø 3) / 0.833 | 0.276 (Ø 3) / 0.223 | 0.50 / 0.56 / 0.93 | 0.39 (1.78) / 0.17 (1.44) s | 52 / 9 s |
| de6_long (6), 117 min | 4 / 4 / 6 | 0.830 / 0.856 | 0.226 / 0.170 | 0.63 / 0.71 / 0.97 | 0.32 (1.49) / 0.15 (0.65) s | 1915 / 276 s |

*Bewertung gegen den Qualitätsmaßstab:*
- **Wort→Sprecher:** bei ≤ 4 Sprechern überall ≥ WLK (0,97–0,99 gegen 0,90–0,96). Bei 6–8 Sprechern mit `max_speakers=8` 0,81–0,99 gegen 0,50–0,71.
- **Sprecher getrennt:** in allen 6- und 8-Sprecher-Dateien ≥ 5 (en6: 5, en8: 7, sonst exakt). Zwei libritts-Stimmen fallen zusammen.
- **Abdeckung:** in 14 von 16 Dateien ≥ WLK. Darunter: de2 −0,5 Punkte (WER dort besser), en8 −0,9 Punkte.
- **WER:** in 15 von 16 Dateien ≤ WLK. Ausnahme en8: +1,0 Punkte.
- **Sprung ins Audio:** Median in 14 von 16 Dateien ≤ WLK (en2/fr2 +0,01 s); p90 bei 6–8 Sprechern deutlich besser, bei de4/en2 0,1–0,2 s schlechter.
- **Einordnung der Ausreißer:** Alle liegen innerhalb der gemessenen Streuung. Whisper ist durch das Temperatur-Fallback nicht deterministisch, und WLK streut zwischen zwei Läufen derselben Datei stark: de6 WER 0,168 → 0,214, fr8 0,258 / 0,323 / 0,247. Ab asr02 deshalb mindestens 2 Läufe je Seite mitteln.
- **Sprache:** `auto` richtig in allen 15 synthetischen Dateien (Wahrscheinlichkeit ≥ 0,99) und in den 4 echten (≥ 0,97), auch mit 20 s Rauschen vorweg. Kein übersetzter Text: die WER liegt überall im Bereich der Ausgangssprache.
  - Die naive Erkennung (erste 30 s) lag hier ebenfalls richtig, 20 s Rauschen reichen also nicht als Härtefall. Die robuste Erkennung (VAD + 4 Abschnitte) kostet fast nichts und bleibt.
  - **WLK liefert über `/asr` gar keine Sprache** (kein `detected_language` in den `lines`), Murmur setzt `meeting.language` heute bei `auto` also nie.
- **`medium` vs. `large-v3-turbo`** (nur Whisper): WER en 0,023–0,033 gegen 0,028–0,051, fr 0,118–0,254 gegen 0,138–0,215. Also gemischt, aber turbo halb so viel GPU-Speicher (2,4 GB) und schneller. Wir bleiben bei `medium` (gleiches Modell wie WLK); turbo ist die Reserve laut Maßstab.

*Ressourcen auf `mai` (RTX 3080, 10 GB):*
- **GPU:** Belegt sind 4,56 GB (WLK 2,67 GB + pyInvoice2Data 2,0 GB). Der Spike-Prozess (Whisper `medium` + pyannote) braucht +4,2–5,1 GB, Spitze also 8,7–9,7 GB mit laufendem WLK.
  - Ohne WLK (nach asr05) sind es ~7 GB.
  - **Solange WLK in asr02–asr04 für Vergleichsmessungen weiterläuft, wird es eng:** Messungen gegen WLK und murmur-asr nacheinander, nie gleichzeitig. Einen Parallelbetrieb gibt es nicht, nach der Umstellung bleiben ~7 GB.
- **RAM:** 2,4 GB für kurze Dateien, **9,4 GB Spitze für 2 h** (pyannote über die ganze Datei; `mai` hat 30 GB). In asr02 beobachten.
- **Laufzeit:** 2–3 min Audio in 5–12 s; **2 h in 4,6 min** (Whisper 183 s + Diarisierung 93 s). WLK braucht wegen Murmurs 4×-Echtzeit-Drossel 33–91 s bzw. 32 min.

*Gefundene Fallen (für asr02):*
- `condition_on_previous_text=True` (Default) hat in fr2 ganze Beiträge verschluckt (Abdeckung 0,74 → 0,94 mit `False`). Deshalb immer `False`.
- Silero-VAD-Parameter: Weder `0.3/800 ms` noch `0.4/600 ms` war insgesamt besser als der Default. **`0.4/600 ms` ließ faster-whisper 1.2.1 bei fr2 reproduzierbar abstürzen** (`IndexError` in `add_word_timestamps`). Der Dienst muss das pro Abschnitt abfangen, z. B. Abschnitt ohne Wortzeiten wiederholen.
- **Schwäche gegenüber Sortformer:** Die Fixture `tts_meeting.ogg` hat zwei extrem ähnliche Stimmen (Kosinus 0,82, verschiedene Suite-Stimmen ≤ 0,39). pyannote erkennt 1 Sprecher, WLK 2; Tuning von `clustering.threshold`/`Fb` hilft nicht. Echte Stimmen klingen weniger gleich; bestätigen lässt sich das erst mit echten Meetings nach der Umstellung.
- Erster WLK-Lauf der 2-h-Datei lief, während meine Experimente dieselbe GPU nutzten: WLK hörte nach 4305 s auf zu transkribieren (Backpressure 1237 s, „FFmpeg read timeout“, Session „idle“ geschlossen). Murmurs Client lief danach (unter Windows) in keinen seiner Timeouts und hing > 40 min. Allein auf der GPU lief WLK sauber durch. Nicht weiter untersucht, `wlk.py` entfällt in asr04.

*Live-Machbarkeit* (`asr/spike/live.py`, Äußerungen per Silero-VAD ≤ 15 s, Whisper `medium` Beam 1 + Embedding `wespeaker-voxceleb-resnet34-LM`, Online-Clustering gegen Sprecher-Mittelwerte):
- **Rechenzeit pro Äußerung 170–300 ms** bei 4,5–6,7 s langen Äußerungen. Live-Text kommt also ~0,3 s nach Ende der Äußerung; der `buffer` alle ~2 s überbrückt die Äußerung selbst.
- Sprache bei allen Dateien ab der ersten Äußerung sicher (≥ 0,8) und richtig.
- **Live-Sprecher:** Schwelle (Kosinus) 0,4–0,5 ist am besten. Trefferquote 0,96 (2 Sprecher), 0,88–0,96 (4), 0,93 (6), 0,85–0,96 (8). Sprecherzahl bis 6 exakt; bei 8 Sprechern fehlt bei 0,4 je einer, bei 0,5 nur noch bei en8. Startwert für asr03: **0,45**.
- Noch nicht gemessen: der Vergleich mit WLK-Live im Echtzeittakt (Maßstab „Live“). Das macht das Echtzeit-Skript in asr03.

*Ablage:* Generator und Auswertung in `asr/testdata/` (bleiben), Spike-Skripte in `asr/spike/` (werden in asr02 gelöscht). Audio und Ergebnisse liegen gitignored unter `asr/testdata/out/` bzw. auf `mai` unter `/root/murmur-asr-spike/`.

---

## asr02 – Dienst: Batch-Transkription

**Status:** ✅
**Ziel:** `murmur-asr` mit `GET /health` und `POST /v1/transcribe` läuft als Container auf `mai:9022`.

- [x] `asr/` mit uv-Projekt, FastAPI-App, `config.py` (einzige Konfigurationsquelle), Dockerfile, eigenständiger `compose.yaml`, `.env.example`, `asr/AGENTS.md` (Stack, Befehle, Regeln analog backend)
- [x] Modelle laden beim Start in ein Volume, `ready` erst danach; Healthcheck im Image
- [x] `POST /v1/transcribe`: Stream-Upload in Temp-Datei, NDJSON-Fortschritt, Ergebnis, Fehlerzeile; Abbruch bei Client-Disconnect; ein GPU-Job zur Zeit, wartende melden `queued`; Temp-Datei wird immer gelöscht
- [x] Wort-→Sprecher-Zuordnung und Segmentbildung als reine Funktionen mit Unit-Tests (Überlappung, Lücken, Sprecherwechsel mitten im Satz, 30-s-Grenze, IDs nach erstem Auftreten)
- [x] Spracherkennung wie unter „Sprache“ (mehrere Abschnitte nach VAD, `language` erzwingbar, nie `translate`)
- [x] API-Tests mit Fake-Modellen (keine GPU): NDJSON-Format, `language` (auto und erzwungen), Disconnect, `ASR_API_KEY`
- [x] `ruff check`, `ruff format --check`, `pytest` grün
- [x] Deploy auf `mai` (eigenes Compose-Projekt, Port 9022); `curl` gegen `tts_meeting.ogg` und die 8-Sprecher-Datei; Ergebnis entspricht dem Spike
- [x] Laufzeit und GPU-Spitze bei einer ≥ 1-h-Datei gemessen

**Akzeptanz:** Auf `mai:9022` erfüllt `POST /v1/transcribe` auf allen Testdateien den [Qualitätsmaßstab](#qualitätsmaßstab-mindestens-wlk) (Tabelle „murmur-asr vs. WLK“, mindestens so gut wie im Spike) und liefert bei `ASR_MAX_SPEAKERS=8` mehr als 4 Sprecher; WLK auf 9020 läuft unverändert weiter; Image deutlich kleiner als die 23 GB von `whisperlivekit:gpu-sortformer` (Größe notieren).

**Notizen:**

*Umsetzung 6.11.2026:*
- `asr/spike/` gelöscht. `asr/testdata/eval.py` (neu, nur stdlib) schickt Dateien an einen laufenden Dienst, speichert `<datei>.<tag>.r<n>.hyp.json` und bewertet sie mit `score.py`.
- Modell-Bibliotheken liegen in der uv-Gruppe `gpu`; `uv sync` lokal installiert sie nicht, die 61 Tests laufen ohne torch in ~4 s.
- Die Temp-Datei lebt nur für Upload + ffmpeg-Dekodierung, danach liegt das Audio nur im Speicher des Jobs (kürzer als geplant). Nicht dekodierbares Audio ergibt HTTP 400 statt einer `error`-Zeile; Fehler der Modelle kommen als `error`-Zeile.
- Bei Stille (Warteschlange, Diarisierung) wiederholt der Dienst alle 10 s die letzte Fortschrittszeile. So bleibt die Verbindung aktiv, und ein Abbruch des Clients wird beim nächsten Schreiben bemerkt.
- Der Abbruch wird geprüft: zwischen Whisper-Segmenten und über den `hook` der pyannote-Pipeline. Auf `mai` endete der Job 4 s nach dem Abbruch von `curl` („job cancelled“); die GPU war danach wieder auf dem Leerlaufwert.
- Der Absturz in `add_word_timestamps` (asr01) wird abgefangen: Der Rest läuft ohne Wortzeiten weiter, die Wörter werden gleichmäßig über das Segment verteilt. Das ist mit einem Fake getestet; mit den Default-VAD-Parametern trat der Absturz auf den Testdaten nicht auf.
- Wort→Sprecher läuft als ein Durchlauf über die zeitlich sortierten Wörter statt Wörter × Sprecherabschnitte und wird gegen eine Brute-Force-Referenz auf Zufallsdaten getestet.
- Image: `python:3.12-slim` statt NVIDIA-Basis (wie im Spike), Nutzer ohne root. **Falle:** `hf_xet` legt seinen Download-Cache in `$HOME` ab, der Nutzer hat keins (Permission denied). Gelöst mit `HF_HOME=/models/hf` im Image.
- Bei einem Ladefehler bleibt `/health` auf `ready=false` und der Docker-Healthcheck auf unhealthy; der Fehler steht im Log.
- Auf `mai`: `/root/murmur-asr` (Kopie von `asr/`), `.env` mit `HF_TOKEN` (aus `.env.diart` übernommen) und `ASR_MAX_SPEAKERS=8`, Volume `murmur-asr_models` (frisch geladen). WLK auf 9020 lief unverändert weiter.

*Messung auf `mai:9022`* (`eval.py --runs 2`, Client unter Windows, `ASR_MAX_SPEAKERS=8`):
- WLK = asr01-Läufe, Spike = asr01 `max_speakers=8`. Alle drei mit dem aktuellen `score.py` neu bewertet.
- asr02 = Mittel aus 2 Läufen. Laufzeit = Wanduhr inkl. Upload.

| Datei | Sprecher WLK / asr02 | Abdeckung WLK / Spike / asr02 | WER WLK / Spike / asr02 | Wort→Sprecher WLK / Spike / asr02 | Sprung Median (p90) WLK / asr02 | Laufzeit asr02 |
|---|---|---|---|---|---|---|
| de2 | 3 / 2 | 0.829 / 0.824 / 0.824 | 0.201 / 0.181 / 0.181 | 0.91 / 0.99 / 0.99 | 0.36 (1.11) / 0.12 (0.56) s | 6.5 s |
| de4 | 4 / 4 | 0.873 / 0.882 / 0.882 | 0.142 / 0.120 / 0.120 | 0.95 / 0.99 / 0.99 | 0.19 (0.55) / 0.12 (0.76) s | 7.0 s |
| de4_silence | 4 / 4 | 0.860 / 0.890 / 0.890 | 0.142 / 0.115 / 0.115 | 0.94 / 0.99 / 0.99 | 0.22 (0.52) / 0.11 (0.75) s | 7.3 s |
| de6 | 4 / 6 | 0.847 / 0.847 / 0.847 | 0.168 / 0.161 / 0.161 | 0.66 / 0.99 / 0.99 | 0.21 (3.80) / 0.15 (0.59) s | 7.0 s |
| de8 | 4 / 8 | 0.831 / 0.864 / 0.853 | 0.181 / 0.149 / 0.155 | 0.57 / 0.97 / 0.96 | 0.44 (1.67) / 0.24 (0.82) s | 10.6 s |
| en2 | 2 / 2 | 0.961 / 0.974 / 0.974 | 0.042 / 0.028 / 0.028 | 0.96 / 0.98 / 0.98 | 0.12 (0.24) / 0.13 (0.37) s | 5.0 s |
| en4 | 4 / 4 | 0.949 / 0.958 / 0.958 | 0.051 / 0.044 / 0.044 | 0.95 / 0.98 / 0.98 | 0.15 (0.33) / 0.14 (0.27) s | 5.3 s |
| en4_silence | 4 / 4 | 0.968 / 0.972 / 0.972 | 0.035 / 0.030 / 0.030 | 0.95 / 0.98 / 0.98 | 0.15 (0.31) / 0.09 (0.31) s | 5.5 s |
| en6 | 4 / 5 | 0.965 / 0.967 / 0.967 | 0.044 / 0.033 / 0.033 | 0.71 / 0.81 / 0.82 | 0.19 (1.32) / 0.10 (0.30) s | 5.2 s |
| en8 | 4 / 7 | 0.961 / 0.952 / 0.952 | 0.041 / 0.051 / 0.051 | 0.50 / 0.86 / 0.86 | 0.26 (1.82) / 0.12 (0.56) s | 5.3 s |
| fr2 | 2 / 2 | 0.882 / 0.885 / 0.885 | 0.157 / 0.142 / 0.142 | 0.95 / 0.97 / 0.97 | 0.17 (0.99) / 0.18 (0.92) s | 6.9 s |
| fr4 | 4 / 4 | 0.855 / 0.884 / 0.884 | 0.175 / 0.138 / 0.138 | 0.90 / 0.97 / 0.97 | 0.24 (0.98) / 0.15 (0.66) s | 6.9 s |
| fr4_silence | 4 / 4 | 0.838 / 0.886 / 0.869 | 0.191 / 0.127 / 0.150 | 0.93 / 0.97 / 0.97 | 0.21 (1.66) / 0.17 (0.92) s | 11.9 s |
| fr6 | 4 / 6 | 0.851 / 0.893 / 0.879 | 0.182 / 0.153 / 0.167 | 0.69 / 0.96 / 0.96 | 0.26 (2.42) / 0.16 (0.42) s | 9.7 s |
| fr8 | 4 / 8 | 0.790 / 0.833 / 0.832 | 0.258 / 0.223 / 0.217 | 0.50 / 0.93 / 0.92 | 0.39 (1.78) / 0.18 (1.23) s | 8.2 s |
| de6_long (117 min) | 4 / 6 | 0.830 / 0.856 / 0.855 | 0.226 / 0.170 / 0.170 | 0.63 / 0.97 / 0.97 | 0.32 (1.49) / 0.15 (0.70) s | 291 s |

- **Ergebnis:** Der Dienst entspricht dem Spike (Abweichungen innerhalb der Whisper-Streuung).
  - Sprache in allen Läufen richtig.
  - Mehr als 4 Sprecher in allen 6- und 8-Sprecher-Dateien.
  - Gegenüber WLK wie in asr01 nur en8 (Abdeckung −0,9, WER +1,0 Punkte) und das p90 der Sprünge bei ≤ 4 Sprechern leicht schlechter, alles andere gleich oder besser.
- `tts_meeting.ogg` per `curl`: `en`, Text vollständig, 1 Sprecher (bekannte Schwäche aus asr01: zwei fast identische Stimmen), 2 s.
- **2-h-Datei:** 290 s (Whisper 190 s, Diarisierung 95 s, der Rest Upload und Dekodierung), also ~24× Echtzeit.
  - GPU-Spitze der ganzen Karte 8,8 GB, mit WLK (2,7 GB) und pyInvoice2Data daneben. Das sind +4,2 GB gegenüber dem Stand vor dem Start (4,56 GB).
  - Im Leerlauf belegt murmur-asr 2,3 GB (Modelle geladen).
  - RAM-Spitze des Containers 8,9 GB.
- **Image `murmur-asr:latest`: 13 GB auf der Platte, 4,5 GB komprimiert** (WLK mit Sortformer 23,3 / 8,4 GB). Fast alles davon sind die CUDA-Bibliotheken der torch-Wheels.
- Aufräumen: Spike-Image `murmur-asr-spike:asr01` (13 GB), Volume `murmur-asr-spike_models` und `/root/murmur-asr-spike` auf `mai` nach Okay des Nutzers gelöscht (6.11.2026).

---

## asr03 – Dienst: Live-Vorschau

**Status:** ✅
**Ziel:** `WS /v1/live` liefert eine Live-Vorschau mit Sprechern, gleichwertig zur heutigen WLK-Vorschau.

- [x] WebSocket: Bytes eines WebM/Opus-Parts annehmen, ffmpeg-Dekodierung als Subprozess (nie Shell), leere Nachricht = Ende, danach letzte Äußerung flushen und `done`
- [x] VAD-Äußerungen, feste Segmente + `buffer`, vollständiger Stand pro Nachricht
- [x] Online-Sprecher-Clustering mit `ASR_MAX_SPEAKERS`; Schwellwert als benannte Konstante, im Spike kalibriert
- [x] Live-Spracherkennung: aus den ersten Äußerungen, danach festgehalten; Test mit englischer und französischer Datei
- [x] Vorrang Live vor Batch (gemeinsame Sperre), mehrere Live-Sessions gleichzeitig
- [x] Sitzungsende ohne Leck: ffmpeg-Prozess, Tasks und Puffer werden bei Abbruch freigegeben
- [x] Tests mit Fake-Modellen: Nachrichtenfolge, Flush am Ende, Abbruch mitten im Stream, Clustering-Funktion
- [x] Manueller Test auf `mai:9022` mit einem kleinen Skript, das eine Datei in 3-s-WebM-Chunks im Echtzeittakt sendet (wie die PWA); parallel ein Batch-Job

**Akzeptanz:** Dieselben Testdateien im Echtzeittakt an WLK-Live und murmur-asr-Live: Verzögerung bis zum Text ≤ WLK, Wortfehlerrate ≤ WLK, Live-Sprecher mindestens so treffsicher (Tabelle in „Notizen“). Ein parallel laufender Batch-Job bremst die Vorschau nicht spürbar; Tests grün.

**Notizen:**

*Umsetzung 6.11.2026:*
- `app/live.py`: ffmpeg dekodiert den Stream fortlaufend (stdin → PCM, nie Shell). Verarbeitet wird, sobald ≥ 2 s neues Audio da sind oder der Decoder 0,3 s ruhig ist (bei 3-s-Chunks also einmal pro Chunk).
  - VAD (Silero aus faster-whisper, CPU) auf dem noch offenen Audio. Eine Äußerung ist fertig, wenn danach ≥ 0,3 s Stille folgt; längere Rede wird bei 8 s geschnitten.
  - Fertige Äußerung: Whisper (Beam 5) + Embedding in einem GPU-Aufruf. Offene Äußerung: Whisper (Beam 1) als `buffer`.
  - Als Kontext bekommt Whisper die letzten 2 Segmente als `initial_prompt` (wie WLK). Das senkte die WER bei fr4 0,204 → 0,184 und bei de4 0,152 → 0,135.
  - Im Speicher liegt nur das noch offene Audio (≤ 8 s + Chunk). Entschiedenes Audio wird sofort verworfen.
- Live-Sprecher: Embedding mit dem Embedding-Modell der pyannote-Pipeline (`pipeline._embedding`, privates Attribut von pyannote 4; kein zweites Modell auf der GPU). Online-Clustering wie im Spike: Schwelle 0,45, Äußerungen < 1 s eröffnen keinen neuen Sprecher, höchstens `ASR_MAX_SPEAKERS`.
- Sprache: `auto` erkennt pro Äußerung und hält die Sprache fest, sobald eine Äußerung mit p ≥ 0,8 kommt. In allen Läufen (de/en/fr) war das die erste Äußerung, richtig erkannt (Log `live language …`).
- Nachrichtenmodell wie geplant, zusätzlich `{"type":"error"}` mit Close 1011 (siehe API). Ein leerer Anfangszustand wird nicht gesendet.
- **GPU-Teilung:** `transcribe.Gpu` statt der einen Sperre.
  - Ein Batch-Job hält die GPU und tritt bei jedem Fortschritt und jedem pyannote-Hook ab, wenn Live-Arbeit ansteht.
  - Eine Live-Session meldet ihren ganzen Verarbeitungsschritt an (`live_step`), sonst schlüpft der Batch-Job zwischen ihre 2–3 Modellaufrufe. Gemessen: 1 Live + Batch kostete vorher +1,0 s Text-Verzögerung, danach +0,5 s.
  - `BATCH_LOCK` (asyncio) hält wie bisher höchstens einen Batch-Job, die anderen melden `queued`.
- **Leck-Fund durch den Abbruch-Test:** Nach `proc.kill()` hing `proc.wait()` für immer, weil niemand mehr das stdout von ffmpeg las (asyncio wartet, bis alle Pipes geschlossen sind). Jetzt räumt `finally` per `communicate()` auf; der Test prüft ffmpeg beendet, keine Tasks übrig, kein `Session`-Objekt mehr im Speicher.
- Code-Review (Subagent): kein Deadlock, kein Leck, nichts doppelt oder verloren in der Schnitt-Arithmetik. Umgesetzt: Bei einem Decoder-Fehler wird erst das bereits Dekodierte geflusht, dann der Fehler gemeldet. Geprüft und verworfen: Auth am WS fehlt nicht (Test), Silero-VAD ist zustandslos pro Aufruf und darf parallel laufen.
- `websockets` ist neue Abhängigkeit (uvicorn braucht es für WS, `live_eval.py` als Client). Keine neue Konfiguration.
- `testdata/live_eval.py` schickt eine Datei als WebM/Opus (48 kHz, wie MediaRecorder) in 3-s-Stücken im Echtzeittakt, an murmur-asr oder mit `--wlk` an WLK-`/asr`.
  - **Text-Verzögerung** wird ohne Zeitstempel gemessen, also für beide Protokolle gleich: alle 0,5 s die angezeigten Wörter zählen; Verzögerung = gesendetes Audio minus Zeitpunkt, zu dem die Wahrheit so viele Wörter gesprochen hatte.
  - „sichtbar“ = feste Segmente + `buffer` (was der Nutzer sieht), „fest“ = nur Segmente. Halluzinierte Zusatzwörter verkürzen den Wert (fr4: 0,0–1,0 s).
- Verworfen beim Tuning: Äußerungen bis 15 s (Spike-Wert) gaben bei de2 Text-Verzögerung p90 11,5 s und Sprecherwechsel-Trefferquote 0,76. 6 s verschlechterten die WER (de2 0,153 → 0,181) bei kaum weniger Verzögerung. 8 s ist der Kompromiss.

*murmur-asr-Live vs. WLK-Live* (`live_eval.py`, Client Windows, je allein auf `mai`, `ASR_MAX_SPEAKERS=8`; Verzögerung Median / p90):
- murmur-asr-Live ist deterministisch: zwei Läufe von fr4 und fr8 waren identisch.
- WLK-Live streut stark: fr4 WER 0,149 / 0,303 (im 2. Lauf 20 s Rückstand und 13 % Text verschluckt), fr8 0,236 / 0,267. Bei fr4/fr8 steht deshalb das Mittel aus 2 WLK-Läufen.

| Datei | Text sichtbar asr / WLK | Text fest asr / WLK | WER asr / WLK | Wort→Sprecher asr / WLK | Sprecher asr / WLK | Ende → `done` asr / WLK |
|---|---|---|---|---|---|---|
| de2 | 5,5 / 9,3 vs. 9,0 / 12,2 s | 8,7 / 12,8 vs. 10,3 / 13,5 s | 0,153 / 0,173 | 0,94 / 0,92 | 2 / 2 | 0,3 / 1,0 s |
| de4 | 4,0 / 6,5 vs. 4,3 / 6,3 s | 7,2 / 10,4 vs. 5,6 / 8,0 s | 0,135 / 0,160 | 0,91 / 0,96 | 4 / 4 | 0,2 / 0,8 s |
| en4 | 3,5 / 5,0 vs. 3,6 / 4,9 s | 6,0 / 8,6 vs. 4,9 / 6,9 s | 0,039 / 0,039 | 0,92 / 0,94 | 4 / 4 | 0,2 / 1,3 s |
| fr4 | 1,0 / 3,1 vs. Ø 9,4 / 19,0 s | 3,6 / 7,1 vs. Ø 13,6 / 22,1 s | 0,184 / Ø 0,226 | 0,92 / Ø 0,93 | 4 / 4 | 0,2 / 1,3 s |
| de8 | 7,5 / 16,5 vs. 9,7 / 14,3 s | 10,5 / 19,6 vs. 11,2 / 17,2 s | 0,201 / 0,201 | 0,79 / 0,58 | 8 / 4 | 0,3 / 1,0 s |
| fr8 | 6,0 / 8,6 vs. Ø 8,0 / 13,3 s | 9,0 / 13,1 vs. Ø 9,5 / 14,4 s | 0,271 / Ø 0,252 | 0,86 / Ø 0,56 | 8 / 4 | 0,2 / 1,2 s |

*Bewertung gegen die Akzeptanz:*
- **Verzögerung bis zum Text:** Der sichtbare Text (inkl. `buffer`) ist im Median überall ≤ WLK. Ausnahme p90 bei de8 (16,5 gegen 14,3 s); dort fehlen murmur-asr mehr Wörter (Coverage 0,814 gegen 0,841), und fehlende Wörter zählen in dieser Messung als „noch nicht angezeigt“. Der feste Text kommt bei de4/en4 ~1 s später als bei WLK, weil murmur-asr erst am Äußerungsende festschreibt. Untergrenze bei 3-s-Chunks: Chunk-Takt + 0,3 s Pause + 0,4 s VAD-Polster.
- **WER:** ≤ WLK in allen Dateien außer fr8 (+1,9 Punkte gegen das WLK-Mittel, innerhalb der WLK-Streuung 0,236–0,267). Die Coverage ist bei fr8 besser (0,826 gegen 0,80–0,81).
  - Der Whisper-Kontext ist insgesamt ein Gewinn (Summe der WER über die 6 Dateien −0,015), aber nicht überall: de4 −0,017, fr4 −0,020, fr8 −0,002, en4 ±0, de2 +0,012, de8 +0,012.
- **Live-Sprecher:**
  - Bei 8 Sprechern deutlich besser: 8 statt 4 erkannt, 0,79–0,86 gegen 0,50–0,61.
  - Bei 2 Sprechern besser (0,94 gegen 0,92).
  - Bei 4 Sprechern etwas schlechter: 0,91–0,92 gegen 0,94–0,96. Ursache: Bei schnellen Sprecherwechseln ohne 0,3 s Pause umfasst eine VAD-Äußerung zwei Sprecher (Wechsel-Trefferquote 0,83–0,86 gegen 0,97–1,0).
  - **Vom Nutzer als gleichwertig akzeptiert** (6.11.2026): Die Live-Labels sind nur Vorschau, das Protokoll kommt aus dem Batch (0,98–0,99).
- **Parallel zum Batch-Job** (2-h-Datei `de6_long`):
  - 1 Live-Session daneben: de4 Text sichtbar 4,5 / 7,3 s statt 4,0 / 6,5 s allein, WER unverändert 0,135; der Batch-Job dauerte 314 s statt 290 s.
  - 3 Live-Sessions (de4, en4, fr4) gleichzeitig mit dem Batch (vor `live_step`): WER und Sprecher unverändert (0,138 / 0,039 / 0,178), sichtbarer Text ~1 s später; Batch 360 s, Ergebnis gleich (WER 0,170, 6 Sprecher).
  - GPU-Spitze der ganzen Karte dabei 8,9 GB (vorher 6,9 GB mit WLK und pyInvoice2Data).
- Offen für später: Feinere Sprecherwechsel im Live (z. B. Embedding-Wechsel innerhalb einer Äußerung erkennen), falls die Vorschau mit echten Meetings stört. Erst nach asr05 mit echten Aufnahmen beurteilen.

---

## asr04 – Murmur auf murmur-asr umstellen

**Status:** ✅
**Ziel:** Murmur nutzt nur noch `murmur-asr`; alle bisherigen Funktionen bleiben erhalten.

- [x] `backend/app/asr.py` ersetzt `wlk.py` (siehe „Änderungen in Murmur“); Worker-Fortschritt: „Transkribiere … / …“, dann „Erkenne Sprecher“; `_suspicious`/Neuanforderung entfernen, „keine Sprache erkannt“ bleibt
- [x] `backend/app/live.py` auf `WS /v1/live` umstellen
- [x] Konfiguration `ASR_BASE_URL`, `ASR_LANGUAGE`, `ASR_API_KEY` mit Aliasen für `WLK_*`; `.env.example` und architecture.md §12
- [x] Health-Check `asr`; OpenAPI-Beschreibung angepasst; Eintrag in architecture.md §14
- [x] `tests/fake_wlk.py` → `tests/fake_asr.py` (Batch + Live); alle Tests umgestellt, inkl. Worker-Kill-Test und Live-Tests; `e2e/stack.py` nutzt den neuen Fake
- [x] architecture.md §1 (Diagramm), §5 (Transkription) und §13 neu geschrieben
- [x] Backend-DoD grün; `npm run e2e` grün; `scripts/smoke.sh` gegen `mai:9022` grün
- [ ] Live-Aufnahme am Handy gegen `mai:9022`: Vorschau mit Sprechern, finales Protokoll

**Akzeptanz:** Upload und Live-Aufnahme laufen end-to-end gegen `murmur-asr`; ein Meeting mit > 4 Personen hat bei `ASR_MAX_SPEAKERS=8` mehr als 4 Sprecher-Labels; dieselben Testdateien einmal durch Murmur mit WLK und einmal mit murmur-asr hochgeladen: gespeichertes Transkript erfüllt den [Qualitätsmaßstab](#qualitätsmaßstab-mindestens-wlk) (prüft, dass beim Einbau nichts verloren geht); alle Prüfungen grün.

**Notizen:**

- **Start trotz integration03 🟨** – vom Nutzer am 6.11.2026 ausdrücklich freigegeben.
- **Umsetzung:** `backend/app/asr.py` schickt den ffmpeg-Stream (alle Parts → 16 kHz mono, Opus 32 kbit/s in WebM) als httpx-Request-Body an `POST /v1/transcribe` und liest NDJSON. Fortschritt: „Transkribiere hh:mm:ss / hh:mm:ss“ (0–80 %), „Erkenne Sprecher“ (80 %), „Warte auf den Transkriptionsdienst“ (`queued`). Gelöscht: Drosselung (`MAX_FEED_SPEED`, `LEAD_S`), Rückstau-Auswertung, `_suspicious`/`SUSPECT_RERUNS`/Stall-Erkennung. „Keine Sprache erkannt“ bleibt (leeres Ergebnis → `JobError`, über die Job-Retries). `live.py`: neue URL, `update`/`done`/`error` statt `lines`/`ready_to_stop`, Bearer-Header bei `ASR_API_KEY`; Part-Logik, `degraded`, Snapshots unverändert.
- **Aliase:** `WLK_BASE_URL`/`WLK_LANGUAGE` sind eigene Felder, die nur greifen, wenn `ASR_*` in keiner Quelle gesetzt ist. Mit `AliasChoices` hätte ein altes `WLK_BASE_URL` in der Umgebung ein neues `ASR_BASE_URL` aus `.env` überstimmt (Review-Fund, Test `test_asr_in_env_file_beats_wlk_in_environment`). Bleibt in einer bestehenden `.env` nur `WLK_BASE_URL=…:9020` stehen, spricht Murmur mit WLK und jeder Job scheitert: beim Umstellen `ASR_BASE_URL` setzen bzw. den alten Eintrag entfernen.
- **Health:** `checks.asr` statt `checks.wlk` (§14). Prüft `GET /health` des Dienstes und meldet `ok` nur bei `ready: true` (Modelle geladen); vorher hätte ein noch ladender Dienst `ok` gemeldet, Jobs aber 503 bekommen.
- **Tests:** `fake_asr.py` dekodiert den Body wie der echte Dienst mit ffmpeg (Dauer, 400 bei unlesbarem Audio), damit die e2e-Specs (Dauer der Aufnahme) weiter echt prüfen. `test_live.py::test_snapshot_is_replayed_to_a_new_sse_client` war ein vorbestehender Race (Snapshot wird nach dem Event im Thread geschrieben, ~1 von 5 Läufen rot): Test wartet jetzt auf den Snapshot. Backend 215 passed / 2 skipped (WeasyPrint lokal), `npm run e2e` 9/9, Frontend-DoD grün.
- **Smoke gegen `mai:9022`:** App-Image lokal gebaut, isoliert gestartet (`AUTH_MODE=dev`, Wegwerf-Nutzer, sonst Defaults → `mai:9022` und echtes LLM): `/api/health?deep=1` → `db/asr/llm ok`; `scripts/smoke.sh` → `SMOKE OK: summary 321 chars, PDF 22501 bytes`.
- **Qualität durch Murmur (Akzeptanz):** alle 21 Testmeetings aus asr01 einmal durch das neue Murmur (→ murmur-asr, `ASR_MAX_SPEAKERS=8` auf mai) und einmal durch ein Image des Vorgänger-Commits (→ WLK :9020) hochgeladen, gespeichertes Transkript über `GET /api/meetings/{id}/transcript` geholt, mit `score.py` bewertet (LLM abgeklemmt, nur Transkription). Pro Zelle WLK / murmur-asr:

  | Datei | Sprecher (Wahrheit/WLK/asr) | Sprache WLK / asr | WER | Abdeckung | Wort→Sprecher | ts_med_s |
  |---|---|---|---|---|---|---|
  | de2 | 2/2/2 | – / de | 0.18 / 0.18 | 0.84 / 0.83 | 0.93 / 0.99 | 0.32 / 0.15 |
  | de4 | 4/4/4 | – / de | 0.15 / 0.13 | 0.87 / 0.88 | 0.94 / 0.98 | 0.21 / 0.13 |
  | de4_silence | 4/4/4 | – / de | 0.14 / 0.12 | 0.87 / 0.90 | 0.95 / 0.98 | 0.19 / 0.13 |
  | de6 | 6/4/6 | – / de | 0.16 / 0.15 | 0.86 / 0.86 | 0.63 / 0.99 | 0.21 / 0.14 |
  | de6_long (2 h) | 6/4/6 | – / de | 0.30 / 0.18 | 0.81 / 0.85 | 0.60 / 0.97 | 0.33 / 0.14 |
  | de6_r2 | 6/4/6 | – / de | 0.18 / 0.15 | 0.85 / 0.86 | 0.63 / 0.99 | 0.18 / 0.14 |
  | de8 | 8/4/8 | – / de | 0.19 / 0.16 | 0.84 / 0.85 | 0.57 / 0.96 | 0.32 / 0.25 |
  | en2 | 2/2/2 | – / en | 0.04 / 0.03 | 0.96 / 0.98 | 0.94 / 0.98 | 0.15 / 0.13 |
  | en4 | 4/4/4 | – / en | 0.04 / 0.04 | 0.96 / 0.97 | 0.97 / 0.98 | 0.13 / 0.11 |
  | en4_silence | 4/4/4 | – / en | 0.06 / 0.03 | 0.95 / 0.97 | 0.96 / 0.95 | 0.14 / 0.09 |
  | en4_silence_r2 | 4/4/4 | – / en | 0.04 / 0.03 | 0.96 / 0.97 | 0.96 / 0.95 | 0.16 / 0.09 |
  | en6 | 6/4/5 | – / en | 0.05 / 0.06 | 0.95 / 0.94 | 0.62 / 0.83 | 0.18 / 0.13 |
  | en8 | 8/4/6 | – / en | 0.06 / 0.05 | 0.95 / 0.95 | 0.49 / 0.79 | 0.20 / 0.12 |
  | fr2 | 2/2/2 | – / fr | 0.16 / 0.14 | 0.87 / 0.89 | 0.93 / 0.97 | 0.25 / 0.16 |
  | fr2_r2 | 2/2/2 | – / fr | 0.14 / 0.14 | 0.88 / 0.89 | 0.94 / 0.97 | 0.18 / 0.16 |
  | fr4 | 4/4/4 | – / fr | 0.19 / 0.14 | 0.86 / 0.89 | 0.91 / 0.98 | 0.19 / 0.19 |
  | fr4_silence | 4/4/4 | – / fr | 0.20 / 0.23 | 0.83 / 0.90 | 0.87 / 0.98 | 0.27 / 0.16 |
  | fr6 | 6/4/6 | – / fr | 0.21 / 0.19 | 0.83 / 0.85 | 0.64 / 0.93 | 0.92 / 0.14 |
  | fr8 | 8/4/7 | – / fr | 0.32 / 0.24 | 0.73 / 0.82 | 0.51 / 0.91 | 0.31 / 0.27 |
  | fr8_r2 | 8/4/7 | – / fr | 0.24 / 0.32 | 0.80 / 0.81 | 0.50 / 0.93 | 0.41 / 0.23 |
  | fr8_r3 | 8/4/7 | – / fr | 0.26 / 0.27 | 0.80 / 0.82 | 0.54 / 0.91 | 0.45 / 0.23 |
  | **Mittel alle 21** | | **0/21 / 21/21 richtig** | **0.157 / 0.141** | **0.871 / 0.888** | **0.763 / 0.949** | **0.271 / 0.157** |
  | Mittel ≤ 4 Sprecher (11) | | | 0.121 / 0.109 | 0.897 / 0.914 | 0.936 / 0.974 | 0.199 / 0.136 |
  | Mittel > 4 Sprecher (10) | | | 0.197 / 0.176 | 0.843 / 0.860 | 0.573 / 0.921 | 0.351 / 0.179 |

  - Im Mittel ist murmur-asr in jeder Kennzahl besser, auch bei ≤ 4 Sprechern. Alle 10 Meetings mit 6–8 Personen haben > 4 Sprecher-Labels (WLK: immer 4); die Anzahl stimmt in 5 von 10 (daneben en6 5/6, en8 6/8, fr8 ×3 je 7/8).
  - **Einzelne Dateien unter WLK:** WER bei en6 (+0.01), fr4_silence (+0.03), fr8_r2 (+0.08), fr8_r3 (+0.01); Abdeckung bei de2 und en6 (−0.01). Geprüft, ob beim Einbau etwas verloren geht: dieselben Dateien direkt an mai:9022 geschickt, einmal so kodiert wie Murmur (Opus 32k), einmal verlustfrei (FLAC). Opus 32k ist nicht schlechter (de2 WER 0.128 statt 0.181, fr4_silence 0.125 statt 0.134). Die Abweichungen sind Eingabe-Empfindlichkeit von Whisper: Leicht anderes Resampling ergibt ±0.03–0.10 WER auf einzelnen Dateien, ebenso bei WLK (fr8_r2: WLK direkt 0.323, über Murmur 0.245). Kein systematischer Verlust; Opus 32k bleibt.
  - Dauer: 21 Dateien (172 min Audio) durch Murmur in 9 min mit murmur-asr, davon 6 min für die 2-h-Datei; mit WLK ~45 min.
- **Doku:** architecture.md §1, §5, §12, §13, §14; README (Konfiguration, Abschnitt „Transkriptionsdienst murmur-asr“, Fehlersuche), `.env.example`, backend/AGENTS.md (Struktur, Test-Fake). Bewusst für asr05 gelassen: Compose-Profil `asr` (baut noch WLK und passt nicht mehr zu Murmur, steht so im README), `docs/whisperlivekit.md`, `scripts/smoke.sh`-Kommentar, Root-AGENTS.md „Externe Dienste“, CHANGELOG.
- **Offen, verschoben:** Live-Aufnahme am Handy gegen `mai:9022` (Checkbox oben bleibt offen). Der Nutzer kann erst prüfen, wenn alle asr-Phasen fertig sind, und hat asr04 am 6.11.2026 trotzdem abgeschlossen. Der Handy-Test gehört zu den ersten echten Meetings nach der Umstellung in asr05.

---

## asr05 – Betrieb, Doku, WLK entfernen

**Status:** ✅ (die Prüfung echter Meetings läuft nach dem Release gemeinsam mit dem Nutzer)
**Ziel:** Der neue Dienst ist der dokumentierte Standard; WLK ist aus dem Repo und von `mai` vollständig gelöscht.

- [x] Compose-Profil `asr` in `compose.yaml` baut `asr/` statt des Submoduls; `docker compose --profile asr config` gültig
- [x] Submodul `external/WhisperLiveKit` entfernen (`.gitmodules`, AGENTS.md-Regel, README-Klonhinweis `--recurse-submodules`/`core.longpaths` prüfen)
- [x] `docs/whisperlivekit.md` durch `docs/asr.md` ersetzen: Einrichtung auf eigenem GPU-Host, HF-Token, Hardware-Empfehlung mit Messwerten aus asr01–asr03, `ASR_MAX_SPEAKERS`, Prüfen, Aktualisieren, Fehlersuche
- [x] README, `docs/development.md`, `docs/deployment.md`, `scripts/smoke.sh`, AGENTS.md (Root und backend: „Externe Dienste“, Befehle, Testregeln) aktualisieren; `CHANGELOG.md`-Eintrag
- [x] **Direkter Wechsel, kein Parallelbetrieb:** Nach Nutzerfreigabe Produktiv-Murmur auf `mai:9022` umstellen und den WLK-Container stoppen (nicht löschen). Rückweg bis zur Löschfreigabe: vorheriges Murmur-Image mit WLK-Konfiguration und WLK-Container wieder starten; die Befehle stehen in den Notizen.
- [ ] Erste echte Meetings nach der Umstellung mit dem Nutzer prüfen (Sprecheranzahl, Textmenge, Sprache, Stichproben zum Gegenhören). Das ist der erste Test mit echten Aufnahmen; einen WLK-Vergleich gibt es dabei nicht mehr
- [x] Nach Nutzerfreigabe WLK auf `mai` vollständig löschen: Container `whisperlivekit` und `whisperlivekit-diart`, Images `whisperlivekit:*`, Volumes, `/root/code/WhisperLiveKit` (inkl. `compose.mai.yml`, `compose.diart.yml`, `.env.diart` mit HF-Token – den Token vorher nach `asr/.env` übernehmen). Vorher die Befehle zeigen und auf ausdrückliches Okay warten

**Akzeptanz:** `grep -ri whisperlivekit` findet nur noch historische Einträge (architecture.md §14, CHANGELOG, Roadmap-Notizen); frischer Klon ohne Submodule startet; Nutzer hat die Umstellung freigegeben.

**Notizen:**

*Repo (6.11.2026):*
- Compose-Profil `asr`: Dienst `asr`, `build: asr`, `gpus: all`, `env_file: asr/.env` (optional), Volume `asr-models`, nur `expose` (Murmur: `ASR_BASE_URL=http://asr:8000`). `docker compose --profile asr config` gültig. Das Image selbst wurde nicht im Profil gebaut (identisch mit `asr/compose.yaml`, auf `mai` gebaut und in Betrieb). `HF_TOKEN` steht nicht mehr in der Root-`.env.example`, sondern nur in `asr/.env`.
- Submodul entfernt: `git rm external/WhisperLiveKit`, `.gitmodules` gelöscht (war danach leer), `.git/modules/…` und der Eintrag in `.git/config` lokal entfernt. Klonen ohne `--recurse-submodules` und ohne `core.longpaths`.
- `docs/asr.md` ersetzt `docs/whisperlivekit.md` (Hardware mit Messwerten asr02–asr04, Qualität, HF, Einrichtung A eigener Host / B Profil, Konfiguration, Prüfen, Aktualisieren, Fehlersuche, Herkunft). Tote Links in architecture.md §14 und roadmap-integration.md auf „Git-Historie“ bzw. `asr.md` umgebogen.
- Zusätzlich: `asr/testdata/live_eval.py` ohne `--wlk`-Modus (Vergleich gegen WLK-Live ist nach dem Löschen nicht mehr möglich), gegen `mai:9022` geprüft. architecture.md (API-Tabelle, Compose, §13, §14), vision.md, asr/AGENTS.md angepasst. Root-AGENTS.md: murmur-asr statt Submodul-Regel, „Externe Dienste“, Befehle und DoD für `asr/`.
- Bewusst behalten: Aliase `WLK_BASE_URL`/`WLK_LANGUAGE` (bestehende `.env`, asr04), historische Einträge in §14, CHANGELOG, Roadmap-Notizen und `session-prompts.md`; README-Bildunterschrift „v1.0 … aus WhisperLiveKit“ (stimmt für die Screenshots).
- **Frischer Klon** (lokaler Klon des Arbeitsstands, ohne Submodule, Windows, Docker): `cp .env.example .env`, nur `PUBLIC_HOST=localhost`, `SESSION_SECRET`, `AUTH_MODE=dev` gesetzt, `docker compose up --build` → `app` healthy, `/api/health?deep=1` → `db/asr/llm ok` (gegen `mai:9022`), `scripts/smoke.sh` → `SMOKE OK: summary 269 chars, PDF 21099 bytes`. Danach Stack, Volumes und Image entfernt.
- Checks: `asr/` ruff + 81 Tests grün; backend/frontend unverändert (nur Doku).

*Betrieb auf `mai` (6.11.2026, vom Nutzer freigegeben):*
- **Es gibt kein Produktiv-Murmur auf `mai`.** Der Nutzer hat festgelegt: murmur-asr läuft auf `mai` unter **`/root/code/murmur-asr`**; Murmur selbst läuft zum Testen als Dev-Build auf dem Entwicklerrechner. Die geplante Umstellung mit Rückweg (altes Image + WLK) entfiel damit; der Rückweg ist mit dem Löschen von WLK bewusst aufgegeben.
- murmur-asr von `/root/murmur-asr` nach `/root/code/murmur-asr` umgezogen: Stand per `git archive HEAD:asr` übertragen (bis auf einen Kommentar identisch mit der laufenden Kopie), `.env` übernommen (`chmod 600`, `HF_TOKEN`, `ASR_MAX_SPEAKERS=8`), alter Container per `docker compose down`, neuer per `up -d --build`. Projektname `murmur-asr` bleibt, das Volume `murmur-asr_models` wurde weiterverwendet (kein Neu-Download). `/health` → `ready:true`, `tts_meeting.ogg` → `en`, Text vollständig.
- Modelle im Volume geprüft: nur `Systran/faster-whisper-medium` (1,5 GB) und `pyannote/speaker-diarization-community-1` (32 MB, enthält Segmentierung, Embedding und PLDA). `wespeaker-voxceleb-resnet34-LM` und `segmentation-3.0` werden nicht geladen; die Freischaltung dafür ist nicht nötig (Abschnitt „Hugging Face“ oben nennt sie noch, maßgeblich ist jetzt [asr.md](asr.md#hugging-face-token-und-freischaltung)).
- **WLK gelöscht:** Container `whisperlivekit` und `whisperlivekit-diart`, Images `whisperlivekit:gpu-sortformer`/`gpu-diart`/`gpu-diart-pa` (~46 GB), Volumes `whisperlivekit_whisperlivekit-cache`, `whisperlivekit_hf-cache`, `whisperlivekit-diart_whisperlivekit-diart-cache`, Netzwerke `whisperlivekit_default`/`whisperlivekit-diart_default`, Ordner `/root/code/WhisperLiveKit` (inkl. `compose.mai.yml`, `compose.diart.yml`, `.env.diart`). Der HF-Token lag vorher schon identisch in der murmur-asr-`.env`. Nicht angefasst: `scribecrate` (`hwdsl2/whisper-server`, Volume `scribecrate_whisper-data`), open-webui, searxng, portainer, pyInvoice2Data.
- **Offen (Freigabe im Agenten-Modus verweigert, Nutzer entscheidet):** alter Ordner `/root/murmur-asr` (Kopie, nicht mehr in Betrieb), ungetaggte Images (`docker image prune`, u. a. das vorherige murmur-asr-Image) und ~120 GB unbenutzter Build-Cache (`docker builder prune -a`, vor allem von den WLK-Builds; trifft auch den Cache anderer Projekte).
- **Dev-Build** auf dem Entwicklerrechner: `.env` mit `ASR_BASE_URL=http://mai.manner.local:9022`, `ASR_LANGUAGE=auto` (LDAP-Login), `docker compose -f compose.yaml -f compose.dev.yaml up --build -d app frontend` → `http://localhost:5173`, `/api/health?deep=1` → `db/asr/llm ok`.
- Doku: [asr.md](asr.md) um Modelle, Herkunft, Lizenzen und Nutzungsbedingungen, HF-Token-Rechte, alle Parameter (Dienst und Murmur), Technik (Batch, Live, GPU-Teilung) und das Setup unter `/root/code/murmur-asr` erweitert; `asr/.env.example` nennt die Modelle mit Lizenz (Namensnennung CC-BY-4.0).
- **Offen:** Erste echte Meetings (Sprecheranzahl, Textmenge, Sprache, Stichproben zum Gegenhören) und der Handy-Test aus asr04 laufen mit dem Nutzer nach dem Release.
