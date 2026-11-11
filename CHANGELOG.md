# Changelog

Format nach [Keep a Changelog](https://keepachangelog.com/de/1.1.0/), Versionen nach [SemVer](https://semver.org/lang/de/). Die REST-API (`/api`, OpenAPI unter `/docs`) ist öffentlicher Vertrag: Breaking Changes nur mit neuer Major-Version und Eintrag in [architecture.md §14](docs/architecture.md#14-entscheidungen-log).

## [0.0.2] – 2026-11-11

### Betrieb

- **Logs bleiben erhalten:** Die App loggt per Docker-Treiber **journald** statt `json-file`, damit Logs das Neu-Erzeugen des Containers (Update, `.env`-Änderung) überstehen. Abrufen mit `journalctl CONTAINER_NAME=murmur-app-1`. Umstellbar mit `LOG_DRIVER` (Dev: `json-file`).
- **Echte Client-IP im Log** hinter einem Reverse Proxy: `FORWARDED_ALLOW_IPS` auf die IP des Proxys setzen.
- **LLM-Diagnose:** Leere oder abgeschnittene LLM-Antworten werden mit `finish_reason` und Tokenzahl geloggt (z. B. wenn das Thinking das Output-Limit aufbraucht).

## [0.0.1] – 2026-11-11

Erste Version.

### Funktionen

- **Live-Aufnahme** in der PWA (iOS, Android, Desktop): Chunks à 3 s landen zuerst in IndexedDB und werden danach idempotent hochgeladen. Netzabbrüche, Reloads, App-Kill und Offline-Start kosten keine Daten. Eine abgebrochene Aufnahme läuft als neuer Abschnitt weiter. Mit Wake Lock und Live-Transkript.
- **Datei-Upload** bis `MAX_UPLOAD_MB` (Default 2 GB), in 5-MB-Slices, wiederaufnehmbar.
- **Transkription on-prem** über den eigenen Dienst **murmur-asr** (Ordner `asr/`, faster-whisper + pyannote): Sprechertrennung bis `ASR_MAX_SPEAKERS`, Spracherkennung pro Meeting, eine 2-h-Aufnahme in ~5 min. Konfiguration `ASR_BASE_URL`, `ASR_LANGUAGE`, `ASR_API_KEY`; Compose-Profil `asr` startet den Dienst aus `asr/` (Konfiguration in `asr/.env`). Einrichtung: [docs/asr.md](docs/asr.md).
- **Sprecher**: umbenennen, Namensvorschläge vom LLM (nur Namen, die im Transkript vorkommen), AD-Namenssuche.
- **Protokoll** per LLM (LiteLLM, anbieterneutral) mit Zusammenfassung, Themen, Beschlüssen, Aufgaben (wer/bis wann), offenen Punkten und nächsten Schritten. Lange Meetings laufen per Map-Reduce. Jeder Eintrag verweist auf Transkriptstellen, unbelegte Einträge werden im Code verworfen, erfundene Fristen und Verantwortliche entfernt. Neu generieren erzeugt eine neue Version.
- **PDF** (WeasyPrint) und **Mail** mit PDF-Anhang, automatisch nach dem ersten Protokoll (Opt-in) oder manuell.
- **Teilen** (lesend) mit anderen AD-Nutzern, auch ohne vorherige Anmeldung: Viewer sehen Protokoll, Transkript, PDF und Audio und können sich das Protokoll mailen, ändern aber nichts. Abschaltbar mit `SHARING_ENABLED=false` (Freigaben bleiben gespeichert).
- **Audio-Wiedergabe** auf iOS: WebM-Aufnahmen werden einmalig nach M4A umgewandelt.
- **Übersicht** aller eigenen und geteilten Meetings mit Suche, Status, Live-Updates per SSE und „Erneut versuchen“.
- **Aufbewahrung**: Audio wird nach `AUDIO_RETENTION_DAYS` gelöscht, Transkript und Protokoll bleiben. Hängengebliebene Aufnahmen werden nach `STALE_RECORDING_HOURS` abgeschlossen.
- **Anmeldung** mit AD/LDAP (optional Gruppenpflicht) und persönliche **API-Tokens** für externe Clients (Cookie und Bearer gleichwertig). Fremde Meetings ergeben immer 404.
- **UI** in Englisch und Deutsch, Light- und Dark-Modus, installierbare PWA mit Update-Hinweis statt Auto-Reload.
- **Betrieb**: Docker Compose mit Caddy (HTTPS, interne CA oder eigenes Zertifikat), ein Anwendungscontainer als uid 10001, SQLite mit automatischen Migrationen, `/api/health?deep=1`, `scripts/backup.sh` und `scripts/restore.sh`.

### Sicherheit

- Caddy setzt HSTS, eine strikte Content-Security-Policy, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `Permissions-Policy` und COOP.
- 1-MB-Body-Limit für alle Anfragen außer dem Audio-Chunk-PUT; Anfragen ohne `Content-Length` werden dort abgewiesen.
- Das Session-Cookie ist immer `Secure`. Nur `AUTH_MODE=dev` auf `localhost` lässt das Flag weg.
- Warnung beim Start, solange LDAP ohne TLS läuft.
- `.env.example` und `asr/.env.example` empfehlen `ASR_API_KEY` im Betrieb.

### Dokumentation

- Betrieb ([docs/deployment.md](docs/deployment.md)): Übersicht, welcher Rechner was macht.
- murmur-asr ([docs/asr.md](docs/asr.md)): Absichern (API-Key, Firewall, Offline-Modus), Einrichtung und Update aus dem Release-Tag, NVIDIA Container Toolkit, Backup.

### Bekannte Grenzen

- Transkriptionsqualität nachgewiesen mit synthetischen Testmeetings (de/en/fr, 2–8 Sprecher); die Prüfung mit echten Meetings und am Handy steht aus. Zwei sehr ähnliche Stimmen können als ein Sprecher erkannt werden.
- Die Gerätematrix und die Langzeitaufnahme am echten Gerät stehen noch aus. Serverseitig sind 3 h Audio nachgewiesen.
- iOS stoppt die Aufnahme bei gesperrtem Display oder im Hintergrund. Die App setzt danach sauber fort.
- LDAP läuft ohne TLS, weil der DC noch kein Zertifikat hat (architecture.md §14).
- Logout löscht nur das Cookie. Die Sitzung bleibt bis zum Ablauf gültig (`SESSION_MAX_AGE_HOURS`).
- Backend-Texte, Mails und PDF sind nur auf Deutsch.
