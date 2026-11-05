# WhisperLiveKit einrichten

Murmur transkribiert nicht selbst. Es streamt das gespeicherte Audio an einen [WhisperLiveKit](https://github.com/QuentinFuxa/WhisperLiveKit)-Server (WLK) und übernimmt Text, Zeiten und Sprecher. Diese Anleitung beschreibt die Konfiguration, mit der Murmur in integration03 zuverlässig lief. Hintergrund zum Protokoll: [architecture.md §5](architecture.md) und §14.

## Die wichtigste Einstellung: `--backend-policy localagreement`

WLKs Default-Policy `simulstreaming` lädt das Whisper-Modell **zweimal** (faster-whisper als Encoder plus das vollständige PyTorch-Modell für WLKs eigenen Decoder) und dekodiert mit Beam 5. Auf `mai` (RTX 3080, 10 GB, geteilt mit einem anderen Dienst) lief der Encoder dabei laufend in **`CUDA failed with error out of memory`**. WLK fängt den Fehler ab, liefert für diesen Schritt keinen Text und schiebt das Audio trotzdem aus dem Fenster. Die Session endet regulär, aber der Text fehlt: zufällig 0 bis 100 %, bei 3 h Audio blieben ~6 % übrig, und der Batch-Endpunkt war genauso betroffen.

Mit `--backend-policy localagreement` dekodiert faster-whisper selbst, mit einer Kopie des Modells:

| | simulstreaming (Default) | localagreement |
|---|---|---|
| GPU-Speicher WLK im Leerlauf | 4,3 GB | 2,2 GB |
| OOM-Fehler bei Murmurs Testläufen | ~22.000 | 0 |
| 3-min-Testdatei, 6 Läufe | 0 – 4 Segmente, oft leer | 6 × voller Text (1.208 – 1.242 Zeichen) |
| Batch-Endpunkt, 3 Läufe | 0, 0, 2 Segmente | 3 × identisch (1.214 Zeichen) |

LocalAgreement gibt Text erst frei, wenn zwei Durchläufe übereinstimmen, und am Ende der Session den Rest (`finish()`). Das kostet etwas Latenz, was bei Murmurs Einspeisung (bis 4× Echtzeit) keine Rolle spielt.

## Hardware

Murmur passt sich der Geschwindigkeit des Servers an. Es speist höchstens 4× Echtzeit ein und pausiert, sobald WLK mehr als 30 s Audio unverarbeitet meldet (`remaining_time_transcription_processing`). Eine stärkere GPU macht die Transkription also schneller, ohne Code- oder Konfigurationsänderung in Murmur.

| GPU-Speicher frei für WLK | Empfehlung |
|---|---|
| < 4 GB | nicht empfohlen (`--model small` als Notlösung, schlechtere Qualität) |
| 4–10 GB (z. B. RTX 3080, geteilt) | `medium` + LocalAgreement (getestet, ~2,2 GB im Leerlauf, Spitze ~3,5 GB) |
| ≥ 16 GB | zusätzlich `--model large-v3` oder `large-v3-turbo` möglich (bessere Erkennung, **ungetestet**) |

Andere GPU-Dienste auf demselben Rechner zählen mit. Zu wenig Speicher zeigt sich nicht als Absturz, sondern als fehlender Text (siehe Fehlersuche).

## Was Murmur von WLK braucht

| Anforderung | Warum |
|---|---|
| `--backend faster-whisper --backend-policy localagreement` | Siehe oben. |
| `--diarization` (Sortformer) und Build-Extra `diarization-sortformer` | Murmur liest Sprecher-Labels aus den `lines`. Ohne das Extra startet `--diarization` nicht. |
| Server-seitiges Dekodieren (Standard, **nicht** `--pcm-input`) | Murmur sendet WebM/Opus. |
| NVIDIA-GPU mit ≥ 6 GB **freiem** Speicher | Im Test lag der Spitzenwert des ganzen Rechners bei 5 GB (WLK + 2 GB eines anderen Dienstes). Andere GPU-Dienste auf demselben Rechner mitrechnen. |
| `--log-level INFO` | Der WLK-Default ist `DEBUG` und schreibt jedes erkannte Token ins Log, also Gesprächsinhalte. |
| Version ≥ Commit `13ee851` (1.11.2026), dem Stand des Submoduls | Damit ist Murmur getestet. Er enthält auch den Fix für [#467](https://github.com/QuentinFuxa/WhisperLiveKit/issues/467) (falsche No-Speech-Prüfung in simulstreaming). |

## Variante A: eigener Server (so läuft `mai.manner.local`)

```bash
git clone https://github.com/QuentinFuxa/WhisperLiveKit.git
cd WhisperLiveKit
git submodule update --init --recursive   # das Dockerfile kopiert third_party/
```

`compose.mai.yml` daneben anlegen:

```yaml
services:
  whisperlivekit:
    build:
      context: .
      dockerfile: Dockerfile
      args:
        EXTRAS: cu129,diarization-sortformer   # ohne diarization-sortformer startet --diarization nicht
    image: whisperlivekit:gpu-sortformer
    container_name: whisperlivekit
    restart: unless-stopped
    gpus: all
    ports:
      - "9020:8000"                            # außen 9020, im Container 8000 (Healthcheck des Images)
    volumes:
      - whisperlivekit-cache:/root/.cache/huggingface/hub
    command:
      - --port
      - "8000"
      - --backend
      - faster-whisper
      - --backend-policy
      - localagreement                         # NICHT weglassen, siehe oben
      - --model
      - medium
      - --diarization
      - --diarization-backend
      - sortformer
      - --sortformer-max-speakers
      - "4"
      - --log-level
      - INFO

volumes:
  whisperlivekit-cache:
```

```bash
docker compose -f compose.mai.yml up --build -d
```

`--host 0.0.0.0` setzt das Image selbst (`ENTRYPOINT`). Beim ersten Start lädt WLK die Modelle ins Volume; `healthy` nach ~30 s, beim ersten Mal länger.

In Murmurs `.env`: `WLK_BASE_URL=http://mai.manner.local:9020`. `WLK_LANGUAGE=auto` erkennt die Sprache pro Meeting; wer nur deutsch aufnimmt, setzt `de`.

## Variante B: im Murmur-Stack mitstarten

Braucht eine NVIDIA-GPU auf dem Murmur-Host. Das Profil `asr` in `compose.yaml` baut WLK aus dem Submodul mit denselben Optionen:

```bash
git submodule update --init --recursive
docker compose --profile asr up --build -d
```

In `.env`: `WLK_BASE_URL=http://whisperlivekit:8000`.

## Mehr als 4 Sprecher (z. B. bis 8)

**Ungetestet** – Murmur ist nur mit Sortformer geprüft. Vor dem Umstellen auf einem zweiten Port ausprobieren.

Sortformer hat fest **4 Sprecher-Kanäle** (`--sortformer-max-speakers` erlaubt nur 1–4). Bei einem fünften Sprecher landet dessen Text bei einem der vier Labels. Murmur selbst hat keine Grenze: Labels laufen `A` … `Z`, danach `S27`, `S28` …; Sprecher-Vorschläge und Protokoll funktionieren mit beliebig vielen.

Für mehr Sprecher gibt es in WLK nur das zweite Backend **diart** (pyannote-Segmentierung + Sprecher-Embeddings, Online-Clustering). WLK reicht kein Sprecherlimit an diart durch; es gilt diarts Default (bis 20 Sprecher). Schritte:

1. Auf Hugging Face mit einem Konto die Nutzungsbedingungen von [pyannote/segmentation-3.0](https://huggingface.co/pyannote/segmentation-3.0) und [pyannote/embedding](https://huggingface.co/pyannote/embedding) akzeptieren und ein Read-Token erzeugen.
2. In `compose.mai.yml`:

   ```yaml
       build:
         args:
           EXTRAS: cu129,diarization-diart        # statt diarization-sortformer
       environment:
         HF_TOKEN: ${HF_TOKEN}                    # Token aus Schritt 1, z. B. in .env neben der Compose-Datei
       command:
         # ... wie oben, aber statt der drei Sortformer-Zeilen:
         - --diarization
         - --diarization-backend
         - diart
   ```

3. `docker compose -f compose.mai.yml up --build -d`, dann `docker logs whisperlivekit` auf Fehler beim Laden der pyannote-Modelle prüfen.
4. Testen mit einer echten Aufnahme mit 5–8 Personen: Stimmen die Sprecherwechsel? Werden Sprecher über die Stunden hinweg wiedererkannt (Online-Clustering kann dieselbe Person nach einer langen Pause als neuen Sprecher führen)? GPU-Speicher mit `nvidia-smi` und `grep -c "out of memory"` beobachten.

Bekannte Nachteile: diart verlangt ältere Abhängigkeiten (Torch < 2.9, siehe WLK `docs/dependency-audit.md`, dort mit Sicherheitshinweisen), die Modelle sind gated (Token nötig), und die Qualität bei Raummikrofonen ist für Murmur nicht gemessen. Wer meist ≤ 4 Personen hat, bleibt bei Sortformer.

## Prüfen

```bash
curl http://mai.manner.local:9020/health
# {"status":"ok","backend":"faster-whisper","ready":true}

docker logs whisperlivekit 2>&1 | grep "Using LocalAgreement"   # Policy aktiv?

curl -F file=@backend/tests/fixtures/tts_meeting.ogg -F response_format=diarized_json \
  http://mai.manner.local:9020/v1/audio/transcriptions
# segments[] mit Text und speaker A/B
```

Danach in Murmur `GET /api/health?deep=1` (WLK erreichbar) und ein Testmeeting von ≥ 10 min. Mehrmals hintereinander dieselbe Datei hochladen: Die Textmenge muss jedes Mal nahezu gleich sein. Kein Segment darf viele Minuten lang sein und nur einen Satz enthalten.

## Aktualisieren

```bash
cd WhisperLiveKit && git pull && git submodule update --init --recursive
docker compose -f compose.mai.yml up --build -d
```

Nach jedem Update die Prüfung oben wiederholen. WLK ändert sich schnell, und Murmur ist nur gegen den Stand des Submoduls getestet.

## Fehlersuche

| Symptom | Prüfen |
|---|---|
| Text fehlt, Menge schwankt zwischen Läufen derselben Datei | `docker logs whisperlivekit 2>&1 \| grep -c "out of memory"`: > 0 bedeutet GPU-Speicher zu knapp. `nvidia-smi` (wer belegt die GPU?), Policy `localagreement` aktiv? Notfalls `--model small` oder andere GPU-Dienste verlegen. Murmur erkennt fehlenden Text (leere oder kaum gefüllte Segmente), fordert das Transkript bis zu zweimal neu an und übernimmt danach das Beste („suspicious transcript“ im Murmur-Log). |
| Meeting endet mit „Im Audio wurde keine Sprache erkannt“ | Wie oben; außerdem prüfen, ob die Datei wirklich Sprache enthält. |
| `Connection refused` / Meeting „Neuer Versuch in …“ | Container läuft? `docker ps`, Port-Mapping 9020→8000. Murmur wiederholt automatisch (`JOB_MAX_ATTEMPTS`). |
| WLK-Session bricht mit Close-Code 1011 ab | Server überlastet. Murmur drosselt schon auf 4× Echtzeit; andere Clients auf demselben Server prüfen. |
