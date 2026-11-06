# Betrieb: Murmur im Firmennetz auf einem Server

Diese Anleitung bringt Murmur auf einen Linux-Server im Firmennetz, mit HTTPS über ein eigenes Zertifikat, sodass Smartphones aufnehmen können. Für die Entwicklung auf dem eigenen Rechner siehe [development.md](development.md).

## Überblick

Murmur ist **ein Container** (`app`): API und PWA auf Port 8000, Daten im Volume `murmur-data`. Davor braucht es einen HTTPS-Proxy, denn Browser geben das Mikrofon nur über HTTPS frei. Zwei Wege:

| | A: mitgelieferter Caddy | B: vorhandener Reverse Proxy (nginx) |
|---|---|---|
| Wann | Server ohne eigenen Proxy | auf dem Server läuft schon nginx mit TLS |
| HTTPS | Caddy im Compose-Stack, Ports 80/443 | nginx, Murmur nur auf `127.0.0.1:8000` |
| Zertifikat | `./certs/cert.pem` + `key.pem` (oder Caddy-eigene CA) | wie bei deinen anderen nginx-Sites |
| Start | `docker compose up -d --build` | `docker compose up -d --build` + nginx-Site |

### Welcher Rechner macht was

| Rechner | Dienst | Port | Einrichtung |
|---|---|---|---|
| **Murmur-Server** (frei wählbar, Linux mit Docker, keine GPU nötig) | Murmur (`app`) + HTTPS-Proxy | 443 (80 → Umleitung) | diese Anleitung, Checkout z. B. `/opt/murmur` |
| `mai.manner.local` (NVIDIA-GPU) | murmur-asr: Transkription, Sprache, Sprecher, Live-Vorschau | 9022 | [asr.md](asr.md), unter `/root/code/murmur-asr` |
| `mai01.manner.local` | LLM (OpenAI-kompatibel) | 8000 | vorhanden, `LLM_*` in `.env` |
| `192.168.136.2` | Active Directory | 389 | vorhanden, `LDAP_*` in `.env` |
| SMTP-Server (optional) | Mailversand | 587 | `SMTP_*` in `.env` |

Reihenfolge beim Aufbau: erst murmur-asr auf `mai` ([asr.md](asr.md#einrichtung-auf-mai)), dann Murmur auf dem Server. Die Smartphones sprechen nur mit dem Murmur-Server; murmur-asr, LLM und AD erreicht nur der Server.

## 1. Voraussetzungen

- Linux-Server mit Docker und Compose v2 (`docker compose version`).
- Ein DNS-Name, z. B. `murmur.manner.local`, der auf den Server zeigt, **auch aus dem WLAN der Handys**.
- Zertifikat für genau diesen Namen (im SAN), am besten von der Firmen-CA. Die Handys müssen der ausstellenden CA vertrauen (Abschnitt 5).
- Der Server erreicht den Transkriptionsdienst murmur-asr (`mai.manner.local:9022`, Einrichtung: [asr.md](asr.md)), den LLM-Server (`mai01.manner.local:8000`), das AD (`192.168.136.2:389`) und optional den SMTP-Server.

## 2. Repository und Konfiguration

```bash
git clone <repo-url> /opt/murmur
cd /opt/murmur
cp .env.example .env
nano .env
```

Pflicht in `.env`:

```dotenv
PUBLIC_HOST=murmur.manner.local
SESSION_SECRET=<python3 -c "import secrets; print(secrets.token_urlsafe(48))">
AUTH_MODE=ldap
LDAP_APP_PASSWORD=<Passwort des Service-Accounts>
```

Empfohlen:
- `LDAP_REQUIRED_GROUP=<DN einer AD-Gruppe>`, damit nicht alle Mitarbeitenden Zugriff haben.
- `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` für das Protokoll per Mail.
- `AUDIO_RETENTION_DAYS` nach Datenschutzvorgabe (Default 30).
- `ASR_API_KEY`: derselbe Wert wie in murmur-asrs `.env` auf `mai`, sobald der Dienst einen Key verlangt ([asr.md](asr.md#absichern)).

`ASR_BASE_URL` und `LLM_*` zeigen in `.env.example` schon auf `mai`/`mai01`. **Keine `WLK_*`-Einträge** übernehmen (aus Murmur 1.x): Sie werden nur gelesen, wenn `ASR_*` fehlt, und zeigen auf den gelöschten WhisperLiveKit-Dienst.

Alle Einstellungen sind in `.env.example` kommentiert. `.env` enthält Passwörter: `chmod 600 .env`.

## 3A. Mit dem mitgelieferten Caddy

Zertifikat ablegen:

```bash
mkdir -p certs
# cert.pem: Serverzertifikat + Zwischenzertifikate (Full Chain), key.pem: privater Schlüssel ohne Passwort
cp murmur-fullchain.pem certs/cert.pem
cp murmur.key certs/key.pem
chmod 600 certs/key.pem
```

In `.env`:

```dotenv
CADDY_TLS=/certs/cert.pem /certs/key.pem
```

Starten:

```bash
docker compose up -d --build
```

Fertig: `https://murmur.manner.local`. Caddy leitet `http://` auf HTTPS um und setzt die Security-Header. Die Ports 80 und 443 müssen frei sein.

Ohne eigenes Zertifikat (`CADDY_TLS=internal`) erzeugt Caddy eine eigene CA, deren Root-Zertifikat dann auf jedes Handy muss. Das beschreibt die [README](../README.md#https-und-root-zertifikat).

## 3B. Hinter einem vorhandenen nginx

**1. Caddy abschalten, Port nur lokal öffnen.** In `.env`:

```dotenv
COMPOSE_FILE=compose.yaml:compose.proxy.yaml
```

[`compose.proxy.yaml`](../compose.proxy.yaml) startet Caddy nicht und veröffentlicht die App auf `127.0.0.1:8000`. Weil `COMPOSE_FILE` in `.env` steht, gilt das für jeden `docker compose`-Befehl und auch für `scripts/backup.sh` und `scripts/restore.sh`.

- Port 8000 belegt: `APP_PORT=8010` in `.env` und in der nginx-Konfiguration anpassen.
- nginx auf einem anderen Host: `APP_BIND=0.0.0.0` in `.env` und den Port per Firewall nur für den nginx-Host öffnen.

**2. App starten:**

```bash
docker compose up -d --build
curl http://127.0.0.1:8000/api/health   # {"status":"ok"}
```

**3. nginx-Site einrichten** mit den Vorlagen aus [`deploy/nginx/`](../deploy/nginx/):

```bash
sudo mkdir -p /etc/nginx/snippets
sudo cp deploy/nginx/murmur-proxy.conf /etc/nginx/snippets/
sudo cp deploy/nginx/murmur.conf /etc/nginx/conf.d/murmur.conf    # Debian/Ubuntu: sites-available + Symlink
sudo nano /etc/nginx/conf.d/murmur.conf   # server_name und Zertifikatspfade anpassen
sudo nginx -t && sudo systemctl reload nginx
```

Was die Vorlage erledigt und warum:

| Einstellung | Grund |
|---|---|
| `client_max_body_size 10m` | Audio kommt in Stücken bis 5 MB. Alles andere begrenzt die App selbst auf 1 MB. |
| `proxy_buffering off`, `proxy_read_timeout 1h` | Der Live-Status kommt per Server-Sent Events; gepuffert bleibt die Anzeige hängen. |
| `proxy_request_buffering off` | Uploads gehen direkt durch, ohne Zwischenspeicher auf der Platte. |
| Security-Header und CSP | Dieselben, die sonst Caddy setzt. `/docs` (Swagger von CDN) ohne CSP. |
| Redirect 80 → 443 | Über `http://` gibt es kein Mikrofon. |

Ein WebSocket-Upgrade ist nicht nötig: Den WebSocket zu murmur-asr öffnet der Server, nicht der Browser.

## 4. Prüfen

```bash
curl https://murmur.manner.local/api/health?deep=1
# {"status":"ok","checks":{"db":"ok","asr":"ok","llm":"ok"}}
```

Ende-zu-Ende-Test (Login, Upload, Transkription, Protokoll, PDF; 1–3 Minuten, braucht `curl` und `jq`):

```bash
SMOKE_USER=<windows-konto> SMOKE_PASSWORD=<passwort> MURMUR_URL=https://murmur.manner.local scripts/smoke.sh
```

`SMOKE OK` heißt: alles verbunden. Das Test-Meeting wird danach gelöscht.

## 5. Smartphones einbinden

1. **Zertifikat vertrauen:** Ist es von der Firmen-CA und die Geräte sind per MDM verwaltet, ist nichts zu tun. Sonst das Root-Zertifikat der CA einmal pro Gerät installieren. Die Schritte für iOS und Android stehen in der [README](../README.md#https-und-root-zertifikat). Wichtig bei iOS: danach unter *Info → Zertifikatsvertrauenseinstellungen* aktivieren.
2. `https://murmur.manner.local` in Safari (iOS) bzw. Chrome (Android) öffnen. Es darf **keine** Zertifikatswarnung kommen, sonst klappt die Aufnahme nicht zuverlässig.
3. Mit dem Windows-Konto anmelden.
4. **Zum Home-Bildschirm hinzufügen** (iOS: Teilen-Menü, Android: Drei-Punkte-Menü → *App installieren*). Murmur läuft dann wie eine App.
5. Probeaufnahme: Aufnahme starten, Mikrofon erlauben, 30 Sekunden sprechen, beenden. Nach einigen Minuten steht das Protokoll da.

Tipps für lange Termine: Handy ans Ladekabel, Bildschirm anlassen (Murmur hält ihn per Wake Lock wach). Bricht das WLAN weg, puffert die App und lädt nach; das Meeting geht nicht verloren.

## 6. Betrieb

| Aufgabe | Befehl |
|---|---|
| Logs | `docker compose logs -f app` |
| Update | `git pull && docker compose up -d --build` (Migrationen laufen automatisch). Vorher den [CHANGELOG](../CHANGELOG.md) lesen; von 1.x auf 2.0: [Abschnitt unten](#update-von-1x-auf-20) |
| Neustart | `docker compose restart app` (laufende Jobs werden fortgesetzt) |
| Backup | `scripts/backup.sh /pfad/zum/backup` |
| Restore | `scripts/restore.sh /pfad/zum/backup/murmur-<datum>.tar` |
| Status | `https://murmur.manner.local/api/health?deep=1` |

Backup täglich per Cron, Ziel außerhalb des Servers (die Datei enthält vertrauliche Meeting-Inhalte):

```cron
30 2 * * * cd /opt/murmur && scripts/backup.sh /mnt/backup/murmur >> /var/log/murmur-backup.log 2>&1
```

Alte Backups löschst du selbst (z. B. `find /mnt/backup/murmur -name 'murmur-*.tar' -mtime +30 -delete`).

Sobald der Domain Controller ein Zertifikat hat: `LDAP_USE_TLS=true` (und ggf. `LDAP_SERVER_PORT=636`) setzen. Bis dahin gehen AD-Passwörter unverschlüsselt durchs LAN; Murmur warnt beim Start im Log.

### Update von 1.x auf 2.0

Murmur 2.0 transkribiert über murmur-asr statt WhisperLiveKit. Gespeicherte Meetings, Transkripte und Protokolle bleiben unverändert, es gibt keine Datenbank-Migration.

1. murmur-asr auf `mai` läuft und ist bereit: `curl http://mai.manner.local:9022/health` → `"ready":true` ([asr.md](asr.md)).
2. Backup: `scripts/backup.sh /pfad/zum/backup`.
3. `.env` anpassen:
   ```dotenv
   # entfernen (alter Dienst, existiert nicht mehr):
   # WLK_BASE_URL=http://mai.manner.local:9020
   # WLK_LANGUAGE=auto
   ASR_BASE_URL=http://mai.manner.local:9022
   ASR_LANGUAGE=auto
   ASR_API_KEY=            # nur, falls murmur-asr einen Key verlangt
   ```
4. `git fetch && git checkout v2.0.0 && docker compose up -d --build`
5. `curl https://<PUBLIC_HOST>/api/health?deep=1` → `checks.asr` ist `ok`; danach `scripts/smoke.sh`.

**Geändert in der API:** `GET /api/health?deep=1` meldet die Transkription als `checks.asr` statt `checks.wlk`. Monitoring, das das alte Feld auswertet, anpassen. Alle anderen Routen sind unverändert.

**Zurück auf 1.x** geht nur mit einem laufenden WhisperLiveKit; das ist auf `mai` gelöscht.

## 7. Häufige Probleme

| Problem | Ursache / Lösung |
|---|---|
| Handy: Mikrofon geht nicht, Aufnahme startet nicht | Seite nicht über `https://` oder Zertifikat nicht vertraut (Warnung im Browser). Abschnitt 5. |
| Live-Status bleibt hängen, aktualisiert erst nach Reload | Proxy puffert: `proxy_buffering off` fehlt (nginx). |
| Upload bricht mit 413 ab | `client_max_body_size` im Proxy zu klein (mind. 10m). |
| 502 Bad Gateway | App läuft nicht oder falscher Port: `docker compose ps`, `curl http://127.0.0.1:8000/api/health`. |
| Caddy startet nicht, Port 80/443 belegt | Es läuft schon ein Webserver: Weg B nehmen. |
| `deep=1` zeigt `asr` oder `llm` nicht `ok` | Server erreicht `mai`/`mai01` nicht: DNS, Firewall, `ASR_BASE_URL`/`LLM_API_BASE` prüfen. `asr` meldet erst `ok`, wenn die Modelle geladen sind ([asr.md](asr.md#fehlersuche)). |
| Login schlägt fehl | `LDAP_*` prüfen, Logs ansehen; testweise `LDAP_REQUIRED_GROUP` leeren. |
| Zertifikat liegt als `.pfx` vor | Umwandeln: `openssl pkcs12 -in murmur.pfx -nokeys -out cert.pem` und `openssl pkcs12 -in murmur.pfx -nocerts -nodes -out key.pem` |
