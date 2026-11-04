# API für externe Clients

Die REST-API von Murmur ist ein öffentlicher Vertrag: Die PWA nutzt exakt dieselben Routen wie jedes Skript oder Gerät (z. B. ein Raspberry Pi mit Raummikrofon). Hintergrund: [architecture.md §4 und §8.1](architecture.md).

- Basis-URL: `https://<PUBLIC_HOST>/api`
- Maschinenlesbar: `https://<PUBLIC_HOST>/openapi.json` (daraus erzeugt das Frontend seine Typen, z. B. mit `openapi-typescript`)
- Interaktiv: `https://<PUBLIC_HOST>/docs`

## 1. Token anlegen

Ein persönliches API-Token handelt **als sein Besitzer**: Die Meetings gehören ihm, er sieht sie in der App, und Mails gehen an seine Adresse.

In der App unter **Einstellungen → API-Zugänge** oder per API (hier mit Session-Cookie):

```bash
curl -sk -c cookies.txt -H 'Content-Type: application/json' \
  -d '{"username":"mmustermann","password":"…"}' https://murmur.example.com/api/auth/login
curl -sk -b cookies.txt -H 'Content-Type: application/json' \
  -d '{"name":"Besprechungsraum 2"}' https://murmur.example.com/api/me/tokens
# → {"id": 3, "name": "…", "token": "mur_…", "expires_at": "…"}
```

Das Token (`mur_` + 43 Zeichen) steht **nur in dieser Antwort**. Danach: `Authorization: Bearer mur_…`. Die Laufzeit ist höchstens `API_TOKEN_MAX_DAYS` (Standard 365 Tage, optional kürzer per `expires_in_days`). Widerrufen mit `DELETE /api/me/tokens/{id}`. Verlässt der Besitzer die Firma (AD-Konto deaktiviert), verlieren seine Tokens spätestens nach 24 h die Gültigkeit.

> Ein Zertifikat der Caddy-eigenen CA (`CADDY_TLS=internal`) kennt `curl` nicht. Entweder `-k` (nur zum Testen) oder `--cacert murmur-root.crt` (siehe README).

## 2. Upload-Ablauf

```bash
H="Authorization: Bearer $MURMUR_TOKEN"; API=https://murmur.example.com/api

# 1. Meeting anlegen (source=upload, mime = Typ der Datei)
ID=$(curl -s -H "$H" -H 'Content-Type: application/json' \
  -d '{"source":"upload","title":"Raum 2 – 14:00","mime":"audio/wav"}' $API/meetings | jq -r .id)

# 2. Datei als einzigen Chunk senden (erlaubt bis MAX_UPLOAD_MB)
curl -s -H "$H" -X PUT --data-binary @meeting.wav $API/meetings/$ID/parts/0/chunks/0

# 3. Abschließen → die Pipeline startet
curl -s -H "$H" -X POST $API/meetings/$ID/finish

# 4. Status abfragen, bis status = done (oder failed)
curl -s -H "$H" $API/meetings/$ID | jq '{status, progress, status_detail, error}'

# 5. Ergebnis holen
curl -s -H "$H" $API/meetings/$ID/summary
curl -s -H "$H" $API/meetings/$ID/summary.pdf -o protokoll.pdf
```

Fertig ist das als Skript: [`scripts/upload.sh`](../scripts/upload.sh) (`MURMUR_URL`, `MURMUR_TOKEN`, Datei als Argument; braucht `curl` und `jq`).

### Status

`recording` / `uploading` → (`finish`) → `queued` → `transcribing` → `summarizing` → `done`. Bei einem Fehler `failed` mit einem deutschen Text in `error`. `POST /meetings/{id}/retry` reiht den Job erneut ein (nicht mehr möglich, wenn das Audio nach `AUDIO_RETENTION_DAYS` gelöscht wurde: 410 `audio_deleted`). `progress` liegt zwischen 0 und 1, `status_detail` ist ein Klartext wie „Erstelle Protokoll“.

Statt Polling: `GET /meetings/{id}/events` ist ein SSE-Strom mit den Events `status` (`status`, `progress`, `status_detail`, `error`) und `live` (Live-Vorschau, nur `source=live`), dazu alle 15 s ein Heartbeat. `curl -N -H "$H" $API/meetings/$ID/events`.

## 3. Große Dateien und Live-Streams: das Chunk-Protokoll

Audio kommt in nummerierten Chunks: `PUT /meetings/{id}/parts/{part}/chunks/{seq}` mit den Bytes im Body (`Content-Type: application/octet-stream`).

| Situation | Antwort |
|---|---|
| `seq == next_seq` | Chunk angehängt, `200 {"next_seq": seq+1}` |
| `seq < next_seq` | Schon vorhanden, `200`, nichts ändert sich (idempotent, Wiederholen ist gefahrlos) |
| `seq > next_seq` | `409 chunk_out_of_order` mit `detail.next_seq`; ab dort neu senden |

Den Stand erfährt man jederzeit mit `GET /meetings/{id}/parts/{part}` (`next_seq`). Eine unterbrochene Übertragung setzt man so fort: Stand lesen, ab `next_seq` weitersenden. Dateien über einige hundert MB schickt man am besten in 5-MB-Scheiben, ein Live-Gerät (`source=live`) sendet alle paar Sekunden einen Chunk, wie es die PWA tut. Nach einer Unterbrechung beginnt ein neuer `part` (`parts/1/…`) desselben Meetings. Mehrere Parts werden zusammengefügt, jeder Part muss für sich ein abspielbarer Strom sein.

`POST /meetings/{id}/finish` schließt alle Parts und startet die Pipeline. Ein Live-Meeting ohne Chunk seit `STALE_RECORDING_HOURS` (Standard 12) schließt der Server selbst ab.

## 4. Fehler

Jeder Fehler hat dieselbe Form:

```json
{"detail": {"code": "meeting_not_found", "message": "Meeting nicht gefunden."}}
```

`code` ist stabil und für Maschinen gedacht, `message` ist ein deutscher Text für Menschen. Fremde und unbekannte Meeting-IDs ergeben **immer 404**, nie 403.

| Status | `code` | Bedeutung |
|---|---|---|
| 401 | `not_authenticated`, `token_invalid`, `token_expired`, `session_invalid`, `account_disabled` | Kein, ungültiges, abgelaufenes oder widerrufenes Token; AD-Konto nicht mehr aktiv |
| 404 | `meeting_not_found`, `summary_not_found`, `part_not_found`, `audio_not_found`, `token_not_found` | Nicht vorhanden (oder nicht deins) |
| 409 | `chunk_out_of_order` (`detail.next_seq`), `meeting_not_open`, `part_closed`, `not_done`, `not_failed`, `audio_not_ready`, `mail_disabled`, `no_email` | Zustand passt nicht zur Anfrage |
| 410 | `audio_deleted` | Audio wurde nach der Aufbewahrungsfrist gelöscht (Transkript und Protokoll bleiben) |
| 413 | `upload_too_large`, `body_too_large` | Audio größer als `MAX_UPLOAD_MB`; JSON-Body über 1 MB |
| 422 | `validation_error`, `no_audio`, `audio_unreadable`, `invalid_cursor`, … | Ungültige Eingabe oder unlesbares Audio |
| 429 | `too_many_attempts` | Login: 5 Fehlversuche, 5 Minuten Sperre |
| 502 / 503 | `mail_failed` / `directory_unavailable`, `media_tool_missing` | Mailserver, AD oder ffmpeg nicht verfügbar |

## 5. Weitere Routen

Alles Weitere steht vollständig in `/docs`: Liste (`GET /meetings?q=&cursor=`), Titel ändern, Löschen (entfernt auch Audio und PDF), Transkript, Audio (mit HTTP-Range), Sprecher lesen und benennen, Protokoll neu erzeugen, PDF per Mail senden, AD-Namenssuche, `GET /config`, `GET /health?deep=1`.

Das Protokoll (`GET /meetings/{id}/summary`) bezeichnet Sprecher als `@A`, `@B`; die Namen liefert `GET /meetings/{id}/speakers`. Jeder Eintrag hat `refs` (Segment-IDs `S0042` = `idx` 42 im Transkript) als Beleg.
