# Transkriptionsdienst murmur-asr

Murmur transkribiert nicht selbst. Es schickt das gespeicherte Audio an den eigenen Dienst **murmur-asr** (Ordner [`asr/`](../asr/), eigenes Image) und übernimmt Text, Zeiten, Sprache und Sprecher. Während der Aufnahme liefert derselbe Dienst die Live-Vorschau.

- **Bausteine:** faster-whisper `medium` (Whisper über CTranslate2) + pyannote.audio 4 mit `pyannote/speaker-diarization-community-1`, ffmpeg zum Dekodieren, Silero-VAD für Live.
- **API** (intern, nicht Teil der Murmur-API): `GET /health`, `POST /v1/transcribe` (Audio als Body, NDJSON-Fortschritt), `WS /v1/live`. Details: [roadmap-asr.md](roadmap-asr.md#api-intern-zwischen-murmur-und-murmur-asr), Entscheidungen: [architecture.md §14](architecture.md#14-entscheidungen-log).
- Bei uns läuft der Dienst auf `mai.manner.local:9022` (RTX 3080, 10 GB).

## Hardware

Gemessen auf `mai` in asr02–asr04 (Whisper `medium`, `ASR_MAX_SPEAKERS=8`):

| | Wert |
|---|---|
| GPU-Speicher im Leerlauf (Modelle geladen) | 2,3 GB |
| GPU-Spitze des Dienstes (2-h-Datei, auch mit Live daneben) | ~4,3 GB (Leerlauf + 2 GB) |
| RAM-Spitze des Containers | 2,4 GB bei 2–3 min Audio, **8,9 GB bei 2 h Audio** |
| Laufzeit Batch | 2–3 min Audio in 5–12 s; **2 h in 4,8 min** (~24× Echtzeit) |
| Laufzeit über Murmur | 21 Testmeetings (172 min Audio) in 9 min, vorher mit WhisperLiveKit ~45 min |
| Live-Vorschau | sichtbarer Text im Median 1–7,5 s nach dem Gesprochenen; `done` 0,2–0,3 s nach Ende |
| Image | 13 GB auf der Platte, 4,5 GB komprimiert (fast alles CUDA-Bibliotheken der torch-Wheels) |
| Modell-Volume | ~3,7 GB |

| GPU-Speicher frei für murmur-asr | Empfehlung |
|---|---|
| < 5 GB | nicht empfohlen |
| 5–10 GB (z. B. RTX 3080, geteilt) | `medium` (getestet) |
| ≥ 12 GB | `large-v3-turbo` oder `large-v3` möglich (asr01: WER gemischt gegenüber `medium`; mit Murmur **ungetestet**) |

Andere GPU-Dienste auf demselben Rechner zählen mit. Es läuft ein Batch-Job zur Zeit (weitere warten mit „Warte auf den Transkriptionsdienst“); Live-Sessions laufen parallel und haben Vorrang. Für lange Meetings ≥ 12 GB RAM frei einplanen.

## Qualität

Synthetische Testmeetings (Piper-Stimmen, de/en/fr, 2–8 Sprecher, eine 2-h-Datei); Generator und Auswertung liegen in [`asr/testdata/`](../asr/testdata/). Mittel über 21 Meetings durch Murmur (asr04), vorher WhisperLiveKit mit Sortformer:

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
- Die Live-Sprecher sind eine Vorschau; bei schnellen Wechseln ohne Pause landet eine Äußerung bei einem Sprecher. Das Protokoll nutzt immer die Batch-Transkription.

## Hugging Face (einmalig)

Die pyannote-Modelle sind „gated“. Ein Mensch muss mit seinem HF-Account einmalig im Browser zustimmen:

1. Auf [pyannote/speaker-diarization-community-1](https://huggingface.co/pyannote/speaker-diarization-community-1) und [pyannote/wespeaker-voxceleb-resnet34-LM](https://huggingface.co/pyannote/wespeaker-voxceleb-resnet34-LM) „Agree and access repository“ klicken.
2. Unter [hf.co/settings/tokens](https://huggingface.co/settings/tokens) einen **Read**-Token erzeugen (fine-grained: „Read access to contents of all public gated repos you can access“).
3. Als `HF_TOKEN` in `asr/.env` auf dem GPU-Host eintragen. Nie ins Repo, nie loggen.
4. Nach dem ersten Start liegen die Modelle im Volume. Danach kann `HF_HUB_OFFLINE=1` gesetzt und der Token entfernt werden.

`GatedRepoError … not in the authorized list` im Log heißt: Schritt 1 fehlt für dieses Modell oder für den Account des Tokens.

## Einrichtung A: eigener GPU-Host (so läuft `mai`)

Voraussetzungen: NVIDIA-Treiber ≥ 570 (CUDA 12.8), Docker mit NVIDIA Container Toolkit.

```bash
# Ordner asr/ auf den Host kopieren (bei uns /root/murmur-asr), dann dort:
cp .env.example .env
nano .env                       # HF_TOKEN, ASR_MAX_SPEAKERS, optional ASR_API_KEY
docker compose up -d --build    # Port 9022 -> 8000
docker compose logs -f asr      # erster Start lädt die Modelle (~3,7 GB), dann "models ready"
```

In Murmurs `.env`:

```dotenv
ASR_BASE_URL=http://mai.manner.local:9022
ASR_LANGUAGE=auto        # oder fest: de, en, fr, …
ASR_API_KEY=             # derselbe Wert wie in asr/.env, falls dort gesetzt
```

Alte Einträge `WLK_BASE_URL`/`WLK_LANGUAGE` liest Murmur nur, wenn `ASR_*` fehlt. Beim Umstellen entfernen, sonst spricht Murmur weiter mit der alten Adresse.

## Einrichtung B: im Murmur-Stack mitstarten

Braucht eine NVIDIA-GPU auf dem Murmur-Host. Das Compose-Profil `asr` baut `asr/` und startet den Dienst im selben Netz:

```bash
cp asr/.env.example asr/.env    # HF_TOKEN usw. eintragen
docker compose --profile asr up --build -d
```

In `.env`: `ASR_BASE_URL=http://asr:8000`. Die Modelle liegen im Volume `asr-models`.

## Konfiguration (`asr/.env`)

| Variable | Default | Zweck |
|---|---|---|
| `ASR_MODEL` | `medium` | faster-whisper-Modell, nur mehrsprachige (`large-v3`, `large-v3-turbo`; nie `*.en`) |
| `ASR_DEVICE` / `ASR_COMPUTE_TYPE` | `cuda` / `float16` | `cpu` / `int8` ohne GPU (langsam) |
| `ASR_MAX_SPEAKERS` | `4` | Obergrenze für Batch und Live. `8` = bis zu 8 Personen (bei uns gesetzt), `0` = automatisch |
| `ASR_DIARIZATION_MODEL` | `pyannote/speaker-diarization-community-1` | pyannote-Pipeline |
| `ASR_DIARIZATION_REVISION` | `3533c8cf…` | gepinnte Revision (Checkpoints sind Pickles, nur geprüfte laden) |
| `ASR_MODELS_DIR` | `/models` | Modell-Volume |
| `ASR_API_KEY` | – | Optional: Jede Route verlangt dann `Authorization: Bearer <key>` |
| `HF_TOKEN` | – | Nur für den ersten Download der gated Modelle |
| `LOG_LEVEL` | `INFO` | Auf INFO stehen nie Transkriptinhalte |

**Mehr Sprecher:** `ASR_MAX_SPEAKERS` höher setzen, dann `docker compose up -d` (kein Rebuild nötig). Murmur selbst hat keine Grenze: Labels laufen `A` … `Z`, danach `S27` …; die Sprecherfarben wiederholen sich nach 8. Mit `4` werden Meetings mit mehr Personen auf 4 Labels verteilt.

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
python testdata/make_meeting.py --suite testdata/out/   # Testmeetings erzeugen (einmalig, Piper-Stimmen)
python testdata/eval.py --url http://mai.manner.local:9022 --runs 2 testdata/out/de8.ogg
uv run python testdata/live_eval.py testdata/out/de4.ogg  # Live im Echtzeittakt
```

## Aktualisieren

```bash
# geänderten Ordner asr/ auf den Host kopieren, dann dort:
docker compose up -d --build
```

Die Modelle bleiben im Volume. Bei neuem `ASR_MODEL` oder neuer `ASR_DIARIZATION_REVISION` wird einmal nachgeladen; dafür muss `HF_TOKEN` gesetzt und `HF_HUB_OFFLINE` aus sein. Danach die Prüfung oben wiederholen.

## Fehlersuche

| Symptom | Prüfen |
|---|---|
| `checks.asr` nicht `ok`, Meetings „Neuer Versuch in …“ | `curl …:9022/health`. Nicht erreichbar: Container läuft? Port 9022, Firewall, `ASR_BASE_URL`. `ready:false`: Modelle laden noch oder Ladefehler (`docker compose logs asr`). |
| `GatedRepoError` / 401 von Hugging Face im Log | Siehe [Hugging Face](#hugging-face-einmalig). |
| `CUDA out of memory` im Log, Jobs scheitern | `nvidia-smi`: Wer belegt die GPU? Andere Dienste verlegen oder kleineres Modell. |
| 401 zwischen Murmur und Dienst | `ASR_API_KEY` in Murmurs `.env` und in `asr/.env` gleich? |
| Meeting endet mit „Im Audio wurde keine Sprache erkannt“ | Enthält die Datei Sprache? Ein reiner Testton (`sample_speech.wav`) ergibt das absichtlich. |
| Zu wenige Sprecher | `ASR_MAX_SPEAKERS` (Default 4). Sehr ähnliche Stimmen fallen zusammen; dann in Murmur umbenennen. |
| Falsche Sprache | `ASR_LANGUAGE` in Murmur fest setzen. Das Log des Dienstes nennt die erkannte Sprache mit Wahrscheinlichkeit. |
| Live-Vorschau „eingeschränkt“, Aufnahme läuft trotzdem | Die Vorschau ist vom Upload entkoppelt; das finale Transkript kommt unabhängig davon. Log des Dienstes (WS `/v1/live`) und Murmur-Log prüfen. |

## Herkunft

Bis Version 1.0 nutzte Murmur WhisperLiveKit mit Sortformer. Sortformer kennt fest 4 Sprecher, und das zweite Backend diart war für Murmur unbrauchbar (Test 6.11.2026: 2 statt 8 Sprecher, ~35 % des Textes). Deshalb entstand murmur-asr (Phasen asr01–asr05, alle Messungen in [roadmap-asr.md](roadmap-asr.md)).
