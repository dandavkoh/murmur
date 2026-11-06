# Changelog

Format nach [Keep a Changelog](https://keepachangelog.com/de/1.1.0/), Versionen nach [SemVer](https://semver.org/lang/de/). Die REST-API (`/api`, OpenAPI unter `/docs`) ist öffentlicher Vertrag: Breaking Changes nur mit neuer Major-Version und Eintrag in [architecture.md §14](docs/architecture.md#14-entscheidungen-log).

## [2.0.1] – 2026-11-06

### Dokumentation

- Betrieb ([docs/deployment.md](docs/deployment.md)): Übersicht, welcher Rechner was macht, und Anleitung „Update von 1.x auf 2.0“ (`WLK_*` entfernen, `checks.asr`).
- murmur-asr ([docs/asr.md](docs/asr.md)): Abschnitt „Absichern“ (API-Key, Firewall, Offline-Modus), Einrichtung und Update aus dem Release-Tag, NVIDIA Container Toolkit, Backup.
- `.env.example` und `asr/.env.example` empfehlen `ASR_API_KEY` im Betrieb.

## [2.0.0] – 2026-11-06

### Geändert

- **Eigener Transkriptionsdienst murmur-asr** (Ordner `asr/`, faster-whisper + pyannote) statt WhisperLiveKit. Erkennt mehr als 4 Sprecher (`ASR_MAX_SPEAKERS`), erkennt die Sprache pro Meeting und transkribiert eine 2-h-Aufnahme in ~5 statt ~32 min. Einrichtung: [docs/asr.md](docs/asr.md).
- Konfiguration `ASR_BASE_URL`, `ASR_LANGUAGE`, `ASR_API_KEY`; `WLK_BASE_URL`/`WLK_LANGUAGE` werden nur noch gelesen, wenn `ASR_*` fehlt.
- **Breaking:** `GET /api/health?deep=1` meldet die Prüfung als `checks.asr` statt `checks.wlk`.
- Compose-Profil `asr` startet murmur-asr aus `asr/` (Konfiguration in `asr/.env`).

### Entfernt

- WhisperLiveKit: Git-Submodul `external/WhisperLiveKit`, `docs/whisperlivekit.md`, gedrosselte Einspeisung, Rückstau-Bremse und Neuanforderung verdächtiger Transkripte. Klonen braucht kein `--recurse-submodules` mehr.

### Bekannte Grenzen

- Qualität nachgewiesen mit synthetischen Testmeetings (de/en/fr, 2–8 Sprecher); die Prüfung mit echten Meetings und am Handy folgt nach dem Release.
- Zwei sehr ähnliche Stimmen können als ein Sprecher erkannt werden.

## [1.0.0] – 2026-11-05

Erste produktive Version.

### Funktionen

- **Live-Aufnahme** in der PWA (iOS, Android, Desktop): Chunks à 3 s landen zuerst in IndexedDB und werden danach idempotent hochgeladen. Netzabbrüche, Reloads, App-Kill und Offline-Start kosten keine Daten. Eine abgebrochene Aufnahme läuft als neuer Abschnitt weiter. Mit Wake Lock und Live-Transkript.
- **Datei-Upload** bis `MAX_UPLOAD_MB` (Default 2 GB), in 5-MB-Slices, wiederaufnehmbar.
- **Transkription on-prem** über WhisperLiveKit mit Sprechertrennung. Gedrosselte Einspeisung mit Rückstau-Bremse, Plausibilitätsprüfung gegen verlorenen Text, Wiederholversuche.
- **Sprecher**: umbenennen, Namensvorschläge vom LLM (nur Namen, die im Transkript vorkommen), AD-Namenssuche.
- **Protokoll** per LLM (LiteLLM, anbieterneutral) mit Zusammenfassung, Themen, Beschlüssen, Aufgaben (wer/bis wann), offenen Punkten und nächsten Schritten. Lange Meetings laufen per Map-Reduce. Jeder Eintrag verweist auf Transkriptstellen, unbelegte Einträge werden im Code verworfen, erfundene Fristen und Verantwortliche entfernt. Neu generieren erzeugt eine neue Version.
- **PDF** (WeasyPrint) und **Mail** mit PDF-Anhang, automatisch nach dem ersten Protokoll (Opt-in) oder manuell.
- **Übersicht** aller eigenen Meetings mit Suche, Status, Live-Updates per SSE und „Erneut versuchen“.
- **Aufbewahrung**: Audio wird nach `AUDIO_RETENTION_DAYS` gelöscht, Transkript und Protokoll bleiben. Hängengebliebene Aufnahmen werden nach `STALE_RECORDING_HOURS` abgeschlossen.
- **Anmeldung** mit AD/LDAP (optional Gruppenpflicht) und persönliche **API-Tokens** für externe Clients (Cookie und Bearer gleichwertig). Fremde Meetings ergeben immer 404.
- **UI** in Englisch und Deutsch, Light- und Dark-Modus, installierbare PWA mit Update-Hinweis statt Auto-Reload.
- **Betrieb**: Docker Compose mit Caddy (HTTPS, interne CA oder eigenes Zertifikat), ein Anwendungscontainer als uid 10001, SQLite mit automatischen Migrationen, `/api/health?deep=1`, `scripts/backup.sh` und `scripts/restore.sh`.

### Sicherheit (Härtung vor dem Release)

- Caddy setzt HSTS, eine strikte Content-Security-Policy, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `Permissions-Policy` und COOP.
- Das 1-MB-Body-Limit gilt jetzt für alle Anfragen außer dem Audio-Chunk-PUT (vorher war jeder PUT ausgenommen). Anfragen ohne `Content-Length` werden dort abgewiesen.
- Das Session-Cookie ist immer `Secure`. Nur `AUTH_MODE=dev` auf `localhost` lässt das Flag weg; vorher entschied der vom Client gesendete Host-Header.
- Warnung beim Start, solange LDAP ohne TLS läuft.

### Bekannte Grenzen

- Die Gerätematrix und die Langzeitaufnahme am echten Gerät (integration03) stehen noch aus. Serverseitig sind 3 h Audio nachgewiesen.
- iOS stoppt die Aufnahme bei gesperrtem Display oder im Hintergrund. Die App setzt danach sauber fort.
- LDAP läuft ohne TLS, weil der DC noch kein Zertifikat hat (architecture.md §14).
- Logout löscht nur das Cookie. Die Sitzung bleibt bis zum Ablauf gültig (`SESSION_MAX_AGE_HOURS`).
- Backend-Texte, Mails und PDF sind nur auf Deutsch.
