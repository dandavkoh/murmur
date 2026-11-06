# Transkriptionsdienst murmur-asr

Murmur transkribiert nicht selbst. Es schickt das gespeicherte Audio an den eigenen Dienst **murmur-asr** (Ordner [`asr/`](../asr/), eigenes Image) und übernimmt Text, Zeiten, Sprache und Sprecher. Während der Aufnahme liefert derselbe Dienst die Live-Vorschau.

Bei uns läuft der Dienst auf **`mai.manner.local:9022`** (RTX 3080, 10 GB), Quellen und Konfiguration in **`/root/code/murmur-asr`**.

Inhalt: [Überblick](#überblick) · [Modelle, Herkunft, Lizenzen](#modelle-herkunft-lizenzen) · [Hugging Face: Token und Freischaltung](#hugging-face-token-und-freischaltung) · [Einrichtung](#einrichtung-auf-mai) · [Absichern](#absichern) · [Konfiguration](#konfiguration) · [Technik](#technik) · [Hardware](#hardware) · [Qualität](#qualität) · [Prüfen](#prüfen) · [Aktualisieren](#aktualisieren) · [Fehlersuche](#fehlersuche)

## Überblick

```
Murmur (backend/app/asr.py) ── POST /v1/transcribe (Audio-Stream) ──► murmur-asr ── NDJSON: Fortschritt, Ergebnis
Murmur (backend/app/live.py) ── WS /v1/live (WebM/Opus-Chunks) ────► murmur-asr ── {update, done, error}
Murmur /api/health?deep=1 ───── GET /health ───────────────────────► murmur-asr ── {ready, model, max_speakers}
```

- **Ein Container, ein Prozess** (uvicorn, ein Worker), FastAPI. Läuft als Nutzer `asr` ohne root.
- **Bausteine:** faster-whisper (Whisper über CTranslate2) für Text und Sprache, pyannote.audio 4 für Sprecher, ffmpeg zum Dekodieren, Silero-VAD (in faster-whisper enthalten) für Pausen.
- **Kein Speicher von Nutzerdaten:** Audio liegt nur während Upload und Dekodierung als Temp-Datei vor, danach nur im RAM des Jobs. Auf INFO werden nie Transkriptinhalte geloggt (nur Dauer, Wortzahl, Sprecherzahl, Sprache).
- Die API ist intern (nicht Teil der öffentlichen Murmur-API). Formate: [roadmap-asr.md](roadmap-asr.md#api-intern-zwischen-murmur-und-murmur-asr). Entscheidungen: [architecture.md §14](architecture.md#14-entscheidungen-log).

## Modelle, Herkunft, Lizenzen

| Was | Modell / Paket | Quelle | Lizenz | Gated (Token nötig) |
|---|---|---|---|---|
| Spracherkennung | Whisper `medium` (OpenAI), als CTranslate2-Modell `Systran/faster-whisper-medium` | [huggingface.co/Systran/faster-whisper-medium](https://huggingface.co/Systran/faster-whisper-medium) | MIT | nein |
| Sprechertrennung | `pyannote/speaker-diarization-community-1`, Revision `3533c8cf8e369892e6b79ff1bf80f7b0286a54ee` | [huggingface.co/pyannote/speaker-diarization-community-1](https://huggingface.co/pyannote/speaker-diarization-community-1) | CC-BY-4.0 | **ja** |
| Pausen-Erkennung | Silero VAD (ONNX, im Paket faster-whisper enthalten) | pip `faster-whisper` | MIT | nein |
| Bibliotheken | faster-whisper 1.2.1, CTranslate2 4.x, pyannote.audio 4.0.7, torch 2.8 (cu128) | PyPI (über `uv.lock` gepinnt) | MIT / MIT / MIT / BSD-3 | – |
| Dekodieren | ffmpeg | Debian-Paket im Image | LGPL/GPL | – |

**`speaker-diarization-community-1` enthält alles für die Sprecher** in einem Repo: ein Segmentierungsmodell (wer spricht wann, bis zu 3 Sprecher gleichzeitig pro Fenster), ein Sprecher-Embedding (WeSpeaker ResNet34, auf VoxCeleb trainiert), eine PLDA-Transformation und VBx-Clustering. Dasselbe Embedding nutzt der Dienst auch für die Live-Sprecher; ein weiteres Modell wird nicht geladen.

**Nutzungsbedingungen:**
- **Whisper / faster-whisper (MIT):** freie Nutzung auch kommerziell; Lizenzhinweis bei Weitergabe beilegen.
- **community-1 (CC-BY-4.0):** freie Nutzung auch kommerziell, auch On-Prem; Bedingung ist die **Namensnennung** (pyannote, Lizenz, Link). Für den internen Betrieb steht sie hier und in [`asr/.env.example`](../asr/.env.example). Wer Murmur weitergibt, nennt pyannote mit Lizenz. Der Download ist „gated“: Hugging Face verlangt einmalig die Zustimmung zu den Bedingungen, dabei fragt pyannote Kontaktdaten ab (z. B. Firma, Verwendungszweck); siehe nächster Abschnitt.
- **Nicht verwendet:** `pyannote/speaker-diarization-precision-2` (kommerzieller Cloud-Dienst von pyannoteAI, widerspricht On-Prem) und `pyannote/speaker-diarization-3.1` (für pyannote 3.x; bräuchte zusätzlich `segmentation-3.0` und `wespeaker-voxceleb-resnet34-LM`).

**Sicherheit:** pyannote-Checkpoints sind Pickles, das Laden kann Code ausführen. Deshalb lädt der Dienst nur `pyannote/*` und nur die gepinnte Revision (`ASR_DIARIZATION_REVISION`). Eine neue Revision vor dem Wechsel auf der Modellseite prüfen.

**Speicherort:** Volume `murmur-asr_models` → `/models` im Container. `/models/whisper` (~1,5 GB, faster-whisper) und `/models/hf` (~32 MB, pyannote und HF-Cache). Nichts davon liegt im Image.

## Hugging Face: Token und Freischaltung

Nur `pyannote/speaker-diarization-community-1` braucht eine Freischaltung. Ein Mensch muss das einmalig im Browser tun; ein Agent darf es nicht. Bei uns ist der Account **`ddk-m`** freigeschaltet (6.11.2026).

1. Mit dem HF-Account einloggen, [pyannote/speaker-diarization-community-1](https://huggingface.co/pyannote/speaker-diarization-community-1) öffnen, das Formular ausfüllen und **„Agree and access repository“** klicken. Die Freischaltung gilt sofort.
2. Unter [hf.co/settings/tokens](https://huggingface.co/settings/tokens) einen Token erzeugen:
   - Typ **Read** genügt, oder
   - **Fine-grained** mit nur „Read access to contents of all public gated repos you can access“ (am wenigsten Rechte, empfohlen). Keine Schreibrechte.
3. Token als `HF_TOKEN` in `/root/code/murmur-asr/.env` eintragen (Datei `chmod 600`). Nie ins Repo, nie in Logs, nie in Murmurs `.env`.
4. Erster Start lädt die Modelle ins Volume. **Danach** sind Token und Internet nicht mehr nötig: `HF_HUB_OFFLINE=1` setzen, Token leeren, `docker compose up -d`. Für einen späteren Modellwechsel beides vorübergehend zurück.

`GatedRepoError … not in the authorized list` im Log heißt: Schritt 1 fehlt für den Account, zu dem der Token gehört. `401 Unauthorized` heißt: Token falsch oder abgelaufen.

## Einrichtung auf `mai`

Voraussetzungen: NVIDIA-Treiber ≥ 570 (CUDA 12.8; `mai` hat 580), Docker mit [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) (Test: `docker run --rm --gpus all ubuntu nvidia-smi` zeigt die GPU), ~15 GB Platte für das Image, ~2 GB für die Modelle, Port 9022 vom Murmur-Server aus erreichbar.

```bash
# Vom Entwicklerrechner: Ordner asr/ des Releases nach mai kopieren (Tag = Murmur-Version, z. B. v2.0.0)
git fetch --tags
git archive --format=tar v2.0.0:asr | ssh root@mai.manner.local 'mkdir -p /root/code/murmur-asr && tar -x -C /root/code/murmur-asr'

# Auf mai
cd /root/code/murmur-asr
cp .env.example .env && chmod 600 .env
nano .env                         # HF_TOKEN, ASR_MAX_SPEAKERS=8, optional ASR_API_KEY
docker compose up -d --build      # Projekt "murmur-asr", Port 9022 -> 8000, Volume murmur-asr_models
docker compose logs -f asr        # erster Start lädt die Modelle, dann "models ready (medium)"
curl localhost:9022/health        # {"status":"ok","ready":true,...}
```

`git archive` überträgt nur eingecheckte Dateien des Tags; `.env` und das Volume bleiben bei einem Update erhalten. murmur-asr und Murmur immer aus demselben Tag betreiben, die interne API ist nur innerhalb eines Releases garantiert.

In Murmurs `.env` (Server oder Entwicklerrechner):

```dotenv
ASR_BASE_URL=http://mai.manner.local:9022
ASR_LANGUAGE=auto        # oder fest: de, en, fr, …
ASR_API_KEY=             # derselbe Wert wie in asr/.env, falls dort gesetzt
```

Alte Einträge `WLK_BASE_URL`/`WLK_LANGUAGE` liest Murmur nur, wenn `ASR_*` fehlt. Entfernen.

**Alternative: im Murmur-Stack mitstarten** (NVIDIA-GPU auf dem Murmur-Host): `cp asr/.env.example asr/.env`, Werte eintragen, `docker compose --profile asr up --build -d`, in `.env` `ASR_BASE_URL=http://asr:8000`. Modelle liegen dann im Volume `asr-models`.

## Absichern

Ohne `ASR_API_KEY` nimmt der Dienst Audio von jedem Rechner im Netz an, und das Audio geht unverschlüsselt per HTTP von Murmur zu `mai`. **Empfohlen für den Betrieb:**

1. **API-Key setzen** (auf `mai` und im Murmur-Server gleich):
   ```bash
   python3 -c "import secrets; print(secrets.token_urlsafe(32))"
   # mai: in /root/code/murmur-asr/.env  ASR_API_KEY=<key>, dann: docker compose up -d
   # Murmur-Server: in .env              ASR_API_KEY=<key>, dann: docker compose up -d
   curl -H "Authorization: Bearer <key>" http://mai.manner.local:9022/health   # ohne Header: 401
   ```
   Zwischen den beiden Neustarts schlagen Jobs fehl und werden automatisch wiederholt (`JOB_MAX_ATTEMPTS`); dafür eine ruhige Zeit wählen.
2. **Port 9022 nur für den Murmur-Server öffnen** (Firewall auf `mai`, z. B. `ufw allow from <murmur-server-ip> to any port 9022`). Das begrenzt auch, wer Audio mitlesen könnte.
3. **Nach dem ersten Start offline gehen:** `HF_HUB_OFFLINE=1` und `HF_TOKEN` leeren (siehe [Hugging Face](#hugging-face-token-und-freischaltung)).

Stand `mai` (6.11.2026): noch ohne Key, Firewall-Regel und Offline-Modus. Für die Entwicklung so belassen; vor dem Produktivbetrieb die drei Punkte umsetzen.

**Backup:** Der Dienst speichert keine Nutzerdaten. Zu sichern ist nur `/root/code/murmur-asr/.env` (Key, Token, Einstellungen), am besten im Passwort-Manager. Die Modelle lädt ein neuer Host selbst nach (mit `HF_TOKEN`).

## Konfiguration

### murmur-asr (`/root/code/murmur-asr/.env`)

Alle Werte sind optional; ohne `.env` gelten die Defaults. Änderungen wirken nach `docker compose up -d` (Neustart, kein Rebuild).

| Variable | Default | Bedeutung und Möglichkeiten |
|---|---|---|
| `ASR_MODEL` | `medium` | faster-whisper-Modell. `medium` ist getestet. `large-v3-turbo` (≈ gleicher GPU-Speicher, schneller, WER in asr01 gemischt) oder `large-v3` (beste Erkennung, ~2× Speicher und Zeit) bei genug GPU. `small` als Notlösung bei < 5 GB. **Nie `*.en`**: die können nur Englisch. Wechsel lädt das Modell neu (Token, Internet). |
| `ASR_DEVICE` | `cuda` | `cpu` ohne GPU: funktioniert, aber 2 h Audio dauern dann Stunden. Nur für Tests. |
| `ASR_COMPUTE_TYPE` | `float16` | Genauigkeit auf der GPU. `int8_float16` spart GPU-Speicher, die Erkennung kann etwas leiden (mit Murmur ungetestet). Mit `cpu`: `int8`. |
| `ASR_MAX_SPEAKERS` | `4` | Obergrenze der Sprecher für Batch und Live. **Bei uns `8`.** `0` = automatisch (pyannote entscheidet; ergab in asr01 dasselbe wie 8). Höher als die echte Anzahl schadet kaum, niedriger legt Personen zusammen. |
| `ASR_DIARIZATION_MODEL` | `pyannote/speaker-diarization-community-1` | pyannote-Pipeline. Nur ändern zusammen mit der Revision und nach Prüfung. |
| `ASR_DIARIZATION_REVISION` | `3533c8cf8e369892e6b79ff1bf80f7b0286a54ee` | Gepinnter Commit des Modell-Repos (Pickle-Sicherheit, reproduzierbar). |
| `ASR_MODELS_DIR` | `/models` | Pfad des Modell-Volumes im Container. |
| `ASR_API_KEY` | leer | Gesetzt: jede Route (auch `/health`, WS) verlangt `Authorization: Bearer <key>`. Murmur schickt ihn mit, wenn dort derselbe `ASR_API_KEY` steht. Leer: offen im Netz, nur sinnvoll in einem vertrauenswürdigen Netz. |
| `HF_TOKEN` | leer | Nur für Downloads der gated pyannote-Modelle (siehe oben). |
| `HF_HUB_OFFLINE` | leer | `1`: keine Verbindung zu Hugging Face; nur lokal vorhandene Modelle. Empfohlen nach dem ersten Start. |
| `LOG_LEVEL` | `INFO` | `DEBUG` für Fehlersuche (enthält Bibliotheks-Details, keine Transkripte vom Dienst selbst). |

Port und Volume stehen in `compose.yaml` (`9022:8000`, `murmur-asr_models`).

### Murmur (`.env`)

| Variable | Default | Bedeutung |
|---|---|---|
| `ASR_BASE_URL` | `http://mai.manner.local:9022` | HTTP-Basis des Dienstes; die WS-URL für Live wird daraus abgeleitet (`ws://…/v1/live`). |
| `ASR_LANGUAGE` | `auto` | `auto`: Sprache pro Meeting erkennen (Whisper kann ~100 Sprachen). Fester Code (`de`, `en`, `fr`, …) erzwingt die Sprache, z. B. wenn ein Meeting mit einem Satz in anderer Sprache beginnt. |
| `ASR_API_KEY` | leer | Bearer-Key für den Dienst, wenn dort gesetzt. |
| `JOB_MAX_ATTEMPTS` | `3` | Wiederholversuche, wenn der Dienst nicht erreichbar ist oder einen Fehler meldet. |

Das Protokoll entsteht unabhängig von der Meeting-Sprache in `SUMMARY_LANGUAGE` (Default Deutsch).

## Technik

### Batch: `POST /v1/transcribe?language=auto`

Murmur fügt alle Audio-Abschnitte eines Meetings per ffmpeg zusammen (16 kHz mono, Opus 32 kbit/s in WebM) und streamt sie als Request-Body. Der Dienst:

1. speichert den Upload als Temp-Datei, dekodiert per ffmpeg zu 16-kHz-PCM im RAM und löscht die Datei. Nicht dekodierbar → HTTP 400.
2. **Sprache** (`auto`): Silero-VAD sucht Sprache, Whisper prüft bis zu 4 Fenster à 30 s und nimmt die Sprache, sobald sie mit p ≥ 0,9 feststeht. So kippt ein Meeting mit stillem oder fremdsprachigem Anfang nicht.
3. **Text:** Whisper mit Wortzeiten, VAD-Filter (Silero-Defaults), `condition_on_previous_text=False` (verhindert verschluckte Passagen), `task=transcribe` (nie Übersetzung). Stürzt die Wortzeit-Berechnung ab (bekannter faster-whisper-Fehler), läuft der Rest ohne Wortzeiten weiter.
4. **Sprecher:** pyannote über die ganze Datei mit `max_speakers`.
5. **Zusammenführen:** Jedes Wort bekommt den Sprecher mit der größten zeitlichen Überlappung, ohne Überlappung den zeitlich nächsten. Neues Segment bei Sprecherwechsel, bei ≥ 1,5 s Pause oder am nächsten Satzende nach 30 s. Sprecher-IDs sind 0, 1, … in der Reihenfolge des Auftretens; Murmur macht daraus `A`, `B`, ….
6. **Antwort** als NDJSON: `progress` (`queued`, `transcribe` mit `done_s`/`total_s`, `diarize`), am Ende `result` (Sprache, Dauer, Segmente) oder `error`. Bei Stille wiederholt der Dienst alle 10 s die letzte Fortschrittszeile.

Bricht Murmur ab (Verbindung zu), endet der Job spätestens am nächsten Prüfpunkt (zwischen Whisper-Segmenten, in pyannote-Hooks). Es läuft höchstens ein Batch-Job; weitere warten (`queued`).

### Live: `WS /v1/live?language=auto`

Murmur reicht die WebM/Opus-Chunks der laufenden Aufnahme (alle 3 s) durch; eine leere Nachricht beendet den Abschnitt.

- ffmpeg dekodiert fortlaufend. Verarbeitet wird, sobald ≥ 2 s neues Audio da sind oder der Decoder 0,3 s ruhig ist.
- Silero-VAD schneidet Äußerungen: fertig nach ≥ 0,3 s Stille, längere Rede wird nach 8 s geschnitten.
- Fertige Äußerung: Whisper (Beam 5) mit den letzten 2 Segmenten als Kontext + Sprecher-Embedding → festes Segment. Offene Äußerung: Whisper (Beam 1) → `buffer` (vorläufiger Text).
- **Live-Sprecher:** Kosinus-Ähnlichkeit des Embeddings gegen den Mittelwert jedes bisherigen Sprechers; unter 0,45 ein neuer Sprecher (höchstens `ASR_MAX_SPEAKERS`), Äußerungen < 1 s eröffnen keinen neuen.
- **Sprache** (`auto`): pro Äußerung erkannt, festgehalten ab der ersten mit p ≥ 0,8.
- Nach jeder Änderung sendet der Dienst den vollständigen Stand (`update`), am Ende `done`, bei Fehlern `error` + Close 1011 (Murmur zeigt dann „eingeschränkt“; die Aufnahme läuft weiter).

Die Live-Labels sind nur eine Vorschau. Das finale Transkript und das Protokoll kommen immer aus dem Batch-Lauf über die gespeicherte Datei.

### GPU-Teilung

Alle Modellaufrufe laufen nacheinander auf einer GPU. Live hat Vorrang: Ein Batch-Job gibt die GPU bei jedem Fortschritt ab, solange eine Live-Session einen Verarbeitungsschritt macht. Gemessen: eine Live-Session neben einer 2-h-Batch-Datei verzögert den Live-Text um ~0,5 s und den Batch um ~8 %.

## Hardware

Gemessen auf `mai` in asr02–asr04 (Whisper `medium`, `ASR_MAX_SPEAKERS=8`):

| | Wert |
|---|---|
| GPU-Speicher im Leerlauf (Modelle geladen) | 2,3 GB |
| GPU-Spitze des Dienstes (2-h-Datei, auch mit Live daneben) | ~4,3 GB |
| RAM-Spitze des Containers | 2,4 GB bei 2–3 min Audio, **8,9 GB bei 2 h Audio** |
| Laufzeit Batch | 2–3 min Audio in 5–12 s; **2 h in 4,8 min** (~24× Echtzeit) |
| Laufzeit über Murmur | 21 Testmeetings (172 min Audio) in 9 min, vorher mit WhisperLiveKit ~45 min |
| Live-Vorschau | sichtbarer Text im Median 1–7,5 s nach dem Gesprochenen; `done` 0,2–0,3 s nach Ende |
| Image | 13 GB auf der Platte, 4,5 GB komprimiert (fast alles CUDA-Bibliotheken der torch-Wheels) |
| Modell-Volume | ~1,5 GB |

| GPU-Speicher frei für murmur-asr | Empfehlung |
|---|---|
| < 5 GB | nicht empfohlen (`small` oder `int8_float16` als Notlösung) |
| 5–10 GB (z. B. RTX 3080, geteilt) | `medium` (getestet) |
| ≥ 12 GB | `large-v3-turbo` oder `large-v3` möglich (mit Murmur **ungetestet**) |

Andere GPU-Dienste auf demselben Rechner zählen mit. Für lange Meetings ≥ 12 GB RAM frei einplanen.

## Qualität

Synthetische Testmeetings (Piper-Stimmen, de/en/fr, 2–8 Sprecher, eine 2-h-Datei); Generator und Auswertung in [`asr/testdata/`](../asr/testdata/). Mittel über 21 Meetings durch Murmur (asr04), vorher WhisperLiveKit mit Sortformer:

| Kennzahl | vorher | murmur-asr |
|---|---|---|
| Wortfehlerrate (WER) | 0,157 | 0,141 |
| Abdeckung (Anteil gesprochener Wörter im Transkript) | 0,871 | 0,888 |
| Wort → richtiger Sprecher | 0,763 | 0,949 |
| … davon Meetings mit 6–8 Personen | 0,573 | 0,921 |
| Sprache erkannt | 0 / 21 | 21 / 21 |

Grenzen:
- TTS-Stimmen sind sauberer als echte Menschen im Raum. Die Qualität im Alltag zeigen erst echte Meetings.
- Zwei sehr ähnliche Stimmen (Fixture `tts_meeting.ogg`) erkennt pyannote als einen Sprecher. Bei 8 Sprechern fallen gelegentlich zwei zusammen (6–7 statt 8 Labels).
- Live-Sprecher: Bei schnellen Wechseln ohne Pause landet eine Äußerung bei einem Sprecher.

## Prüfen

```bash
curl http://mai.manner.local:9022/health
# {"status":"ok","ready":true,"model":"medium","max_speakers":8}   ready=false, solange die Modelle laden

curl -sN --data-binary @backend/tests/fixtures/tts_meeting.ogg \
  "http://mai.manner.local:9022/v1/transcribe?language=auto"
# progress-Zeilen, dann {"type":"result","language":"en",…,"segments":[…]}
```

Danach in Murmur `GET /api/health?deep=1` (`checks.asr` ist erst bei geladenen Modellen `ok`) und `scripts/smoke.sh`. Gründlicher, mit Bewertung gegen die Wahrheit der Testmeetings:

```bash
cd asr
python testdata/make_meeting.py --suite testdata/out/      # Testmeetings erzeugen (einmalig, Piper-Stimmen)
python testdata/eval.py --url http://mai.manner.local:9022 --runs 2 testdata/out/de8.ogg
uv run python testdata/live_eval.py testdata/out/de4.ogg  # Live im Echtzeittakt
```

## Aktualisieren

```bash
git archive --format=tar v<neue-version>:asr | ssh root@mai.manner.local 'tar -x -C /root/code/murmur-asr'
ssh root@mai.manner.local 'cd /root/code/murmur-asr && docker compose up -d --build'
```

Modelle und `.env` bleiben. Bei neuem `ASR_MODEL` oder neuer `ASR_DIARIZATION_REVISION` wird einmal nachgeladen (`HF_TOKEN` gesetzt, `HF_HUB_OFFLINE` aus). Danach die Prüfung oben wiederholen. Alte Images aufräumen: `docker image prune`.

## Fehlersuche

| Symptom | Prüfen |
|---|---|
| `checks.asr` nicht `ok`, Meetings „Neuer Versuch in …“ | `curl …:9022/health`. Nicht erreichbar: Container läuft (`docker compose ps` in `/root/code/murmur-asr`)? Port 9022, Firewall, `ASR_BASE_URL`. `ready:false`: Modelle laden noch oder Ladefehler (`docker compose logs asr`). |
| `GatedRepoError` / 401 von Hugging Face im Log | Siehe [Hugging Face](#hugging-face-token-und-freischaltung). |
| `CUDA out of memory` im Log, Jobs scheitern | `nvidia-smi`: Wer belegt die GPU? Andere Dienste verlegen, `int8_float16` oder kleineres Modell. |
| 401 zwischen Murmur und Dienst | `ASR_API_KEY` in Murmurs `.env` und in `/root/code/murmur-asr/.env` gleich? |
| Meeting endet mit „Im Audio wurde keine Sprache erkannt“ | Enthält die Datei Sprache? Ein reiner Testton (`sample_speech.wav`) ergibt das absichtlich. |
| Zu wenige Sprecher | `ASR_MAX_SPEAKERS` (Default 4). Sehr ähnliche Stimmen fallen zusammen; dann in Murmur umbenennen. |
| Falsche Sprache | `ASR_LANGUAGE` in Murmur fest setzen. Das Log des Dienstes nennt die erkannte Sprache mit Wahrscheinlichkeit. |
| Live-Vorschau „eingeschränkt“, Aufnahme läuft trotzdem | Die Vorschau ist vom Upload entkoppelt; das finale Transkript kommt unabhängig davon. Log des Dienstes (WS `/v1/live`) und Murmur-Log prüfen. |

## Herkunft

Bis Version 1.0 nutzte Murmur WhisperLiveKit mit Sortformer. Sortformer kennt fest 4 Sprecher, und das zweite Backend diart war für Murmur unbrauchbar (Test 6.11.2026: 2 statt 8 Sprecher, ~35 % des Textes). Deshalb entstand murmur-asr (Phasen asr01–asr05, alle Messungen in [roadmap-asr.md](roadmap-asr.md)). WhisperLiveKit ist seit asr05 aus dem Repo und von `mai` gelöscht.
