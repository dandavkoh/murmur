# Session-Prompts

Für **jede Phase eine neue Agent-Session** öffnen und den passenden Block hineinkopieren. Die Reihenfolge ist fest. Erst die nächste Phase starten, wenn die vorige in der Roadmap auf ✅ steht und committet ist.

Jeder Prompt ist eigenständig: Der Agent liest selbst `AGENTS.md`, die Architektur und die Roadmap. Die Prompts ergänzen nur, worauf es in der jeweiligen Phase besonders ankommt.

## Vorbereitung (einmalig, von Hand)

```bash
git init
```
```bash
git submodule add https://github.com/QuentinFuxa/WhisperLiveKit external/WhisperLiveKit
```
```bash
git add . && git commit -m "docs: project plan, architecture and roadmaps"
```

Außerdem `sample_speech.wav` nach `backend/tests/fixtures/sample_speech.wav` kopieren. Sie wird ab backend04 gebraucht.

---

## Backend

### backend01

```text
Starte Phase backend01 gemäß AGENTS.md.
Lies zuerst docs/vision.md, docs/architecture.md und den Abschnitt backend01 in docs/roadmap-backend.md.

Besonders wichtig:
- Prüfe, ob das Submodul external/WhisperLiveKit existiert. Falls nicht, lege es an.
- .env.example im Repo-Root muss ALLE Variablen aus architecture.md §12 enthalten, gruppiert und auf Deutsch kommentiert. LDAP-Werte als Beispiel eintragen, Passwörter und Secrets leer lassen.
- Settings in app/config.py sind die einzige Konfigurationsquelle. Fehlt ein Pflichtwert, gibt es eine klare Fehlermeldung beim Start.
- Lege die .vscode-Dateien wie in der Roadmap beschrieben an.

Arbeite die Aufgabenliste vollständig ab. Prüfe die Akzeptanzkriterien selbst, indem du die Befehle ausführst (inklusive docker compose up --build). Aktualisiere dann die Roadmap (Checkboxen, Status ✅, Notizen) und committe mit der Message "backend01: project skeleton & tooling".
```

### backend02

```text
Starte Phase backend02 gemäß AGENTS.md.
Lies zuerst docs/architecture.md (§2.3, §2.4, §3) und den Abschnitt backend02 in docs/roadmap-backend.md.

Besonders wichtig:
- Das Datenmodell entspricht exakt architecture.md §3, inklusive der Tabelle api_token und des Feldes user.ad_checked_at.
- Für SQLite gelten WAL, foreign_keys=ON und busy_timeout. Alembic-Migrationen laufen beim App-Start automatisch.
- storage.py schreibt nur unter DATA_DIR und prüft MAX_UPLOAD_MB.

Arbeite die Aufgabenliste vollständig ab und prüfe die Akzeptanzkriterien selbst. Aktualisiere die Roadmap und committe mit der Message "backend02: database, models, storage".
```

### backend03

```text
Starte Phase backend03 gemäß AGENTS.md.
Lies zuerst docs/architecture.md (§4, §8, §8.1) und den Abschnitt backend03 in docs/roadmap-backend.md.

Besonders wichtig:
- current_user akzeptiert Session-Cookie UND Bearer-Token. Keine Route prüft selbst, woher der Nutzer kommt.
- owned_meeting gibt für fremde oder unbekannte IDs 404 zurück.
- LDAP-Filter werden immer escaped. Passwörter und Tokens erscheinen nie in Logs.
- Für API-Tokens wird nur der Hash gespeichert. Der AD-Abgleich läuft höchstens alle 24 h.
- Einheitliches Fehlerformat {"detail": {"code", "message"}}.
- Den Test mit echtem AD-Konto mache ich selbst. Gib mir am Ende fertige curl-Befehle für Login, /auth/me, Token anlegen und /auth/me per Bearer.

Arbeite die Aufgabenliste vollständig ab und prüfe die Akzeptanzkriterien selbst (mit AUTH_MODE=dev). Aktualisiere die Roadmap und committe mit der Message "backend03: LDAP auth, sessions, API tokens, ownership".
```

### backend04

```text
Starte Phase backend04 gemäß AGENTS.md.
Lies zuerst docs/architecture.md (§3, §4, §8.1) und den Abschnitt backend04 in docs/roadmap-backend.md.

Besonders wichtig:
- Das Chunk-Protokoll muss idempotent sein: seq < next_seq ergibt 200, seq > next_seq ergibt 409 mit next_seq.
- Ein Upload als einzelner Chunk (seq=0) muss funktionieren.
- Die Ownership-Matrix-Tests decken jede Meeting-Route ab, jeweils mit Cookie und mit Token.
- ffprobe/ffmpeg werden nur über asyncio.create_subprocess_exec aufgerufen, nie über eine Shell.
- Nutze backend/tests/fixtures/sample_speech.wav.

Arbeite die Aufgabenliste vollständig ab. Prüfe die Akzeptanzkriterien selbst, auch den curl-Ablauf aus architecture.md §8.1 gegen den laufenden Server. Aktualisiere die Roadmap und committe mit der Message "backend04: meetings API & audio ingest".
```

### backend05

```text
Starte Phase backend05 gemäß AGENTS.md.
Lies zuerst docs/architecture.md (§5, §7) und den Abschnitt backend05 in docs/roadmap-backend.md.

Beginne mit dem Spike, BEVOR du Pipeline-Code schreibst:
- Lies den Server-Code in external/WhisperLiveKit (WebSocket /asr und /v1/audio/transcriptions).
- Teste beide Wege gegen den echten Server WLK_BASE_URL=http://mai.manner.local:9020 mit backend/tests/fixtures/sample_speech.wav.
- Erzeuge per ffmpeg eine lange Testdatei (sample_speech.wav vielfach aneinandergehängt, ca. 1 h) und miss Laufzeit, Stabilität und Sprecher-Konsistenz. Prüfe auch, ob WLK schneller als Echtzeit eingespeistes Audio verträgt.
- Trage das Ergebnis mit Begründung in architecture.md §14 ein und passe §5 an, falls nötig.
- Zeige mir das Spike-Ergebnis kurz, bevor du mit der Umsetzung beginnst, falls es vom Plan abweicht.

Danach:
- Worker neustart-sicher bauen (running → queued beim Start, atomarer Claim, Retry mit Backoff).
- SSE-Broadcaster und fake_wlk.py für die Tests.
- Teste den Prozess-Kill mitten in der Transkription wirklich.

Aktualisiere die Roadmap und committe mit der Message "backend05: job worker & transcription pipeline".
```

### backend06

```text
Starte Phase backend06 gemäß AGENTS.md.
Lies zuerst docs/architecture.md (§5 Punkt 2 und 3) und den Abschnitt backend06 in docs/roadmap-backend.md.

Besonders wichtig:
- Die Live-Vorschau darf den Ingest NIE blockieren oder stören. Fehler der WLK-Session werden nur geloggt und als "degraded" gemeldet.
- Der Snapshot in meeting.live_snapshot wird gedrosselt gespeichert.
- Prüfe manuell mit einem Skript, das sample_speech.wav in 3-s-Chunks per PUT sendet, während ein SSE-Client (curl -N) mitliest. Prüfe es einmal gegen den echten WLK und einmal mit gestopptem Fake-WLK.

Aktualisiere die Roadmap und committe mit der Message "backend06: live transcript preview".
```

### backend07

```text
Starte Phase backend07 gemäß AGENTS.md.
Lies zuerst docs/architecture.md (§6 „Anbindung“ und „Sprecher-Namensvorschläge“) und den Abschnitt backend07 in docs/roadmap-backend.md.

Besonders wichtig:
- app/llm.py ist der EINZIGE Weg zum LLM. Nutze ausschließlich LiteLLM, ohne anbieterspezifischen Code. LLM_EXTRA_BODY wird unverändert durchgereicht.
- <think>-Blöcke entfernen, Ausgabe mit Pydantic validieren, bei Fehlern einen Reparatur-Retry machen.
- Prompts liegen als Dateien in app/prompts/.
- Ein Fehler im speakers-Job ist nicht fatal, die Pipeline läuft mit summarize weiter.
- Teste gegen das echte LLM (LLM_API_BASE=http://mai01.manner.local:8000/v1, LLM_MODEL=openai/nvidia/Qwen3.8-27B-NVFP4). Für sample_speech.wav sollen "Steve" und "Katie" vorgeschlagen werden. In den Unit-Tests nur litellm mock_response verwenden.

Aktualisiere die Roadmap und committe mit der Message "backend07: speaker mapping & LLM suggestions".
```

### backend08

```text
Starte Phase backend08 gemäß AGENTS.md.
Lies zuerst docs/vision.md (Leitprinzip 1) und docs/architecture.md (§6 komplett), dann den Abschnitt backend08 in docs/roadmap-backend.md.

Besonders wichtig:
- Nichts erfinden: Einträge ohne gültige Segment-refs werden im CODE verworfen. Dafür gibt es Tests.
- Token-Budget mit litellm.token_counter berechnen. Single-Pass, wenn es passt, sonst Map → Reduce (hierarchisch, falls nötig). Teste den Map-Reduce-Pfad mit kleinem LLM_CONTEXT_TOKENS.
- Spätere Aussagen gewinnen bei Widersprüchen, etwa bei revidierten Beschlüssen.
- Sprecher werden nur als @A, @B referenziert.
- Mach einen Qualitätscheck mit dem echten LLM. Erzeuge dafür ein realistisches, mindestens 1 h langes deutsches Test-Transkript mit Beschlüssen, Aufgaben, offenen Punkten und einem revidierten Beschluss. Speichere es als Fixture und prüfe, ob das Protokoll faktentreu ist. Fasse das Ergebnis in den Roadmap-Notizen zusammen.

Aktualisiere die Roadmap und committe mit der Message "backend08: grounded map-reduce summaries".
```

### backend09

```text
Starte Phase backend09 gemäß AGENTS.md.
Lies zuerst docs/architecture.md (§9) und frontend/AGENTS.md (Abschnitt „Design“ für Farben und Fonts), dann den Abschnitt backend09 in docs/roadmap-backend.md.

Besonders wichtig:
- Das PDF soll richtig gut aussehen: Murmur-Farben, klare Typografie, Aufgaben-Tabelle (Was/Wer/Bis), Seitenzahlen, @A durch Namen ersetzt. Rendere ein Beispiel-PDF aus dem Fixture von backend08, sieh es dir als Bild an (z. B. per pdftoppm) und verbessere das Layout, bis es stimmt.
- Mailversand nur, wenn SMTP_HOST gesetzt ist und der Nutzer email_summary aktiviert hat. In Tests aiosmtpd verwenden.
- Den Versand über den echten Mailserver teste ich selbst. Sag mir am Ende, welche SMTP-Werte ich in .env setzen muss.

Aktualisiere die Roadmap und committe mit der Message "backend09: PDF export & email delivery".
```

### backend10

```text
Starte Phase backend10 gemäß AGENTS.md.
Lies zuerst docs/architecture.md (§10, §11, §8.1) und den Abschnitt backend10 in docs/roadmap-backend.md.

Besonders wichtig:
- Die OpenAPI-Spezifikation muss vollständig sein (Response-Modelle, Beschreibungen, Fehlercodes, BearerAuth), denn externe Clients und das Frontend generieren daraus ihre Typen.
- Schreibe docs/api.md für externe Clients plus scripts/upload.sh (Token, Upload, Status-Polling, Summary holen).
- Finales Dockerfile mit non-root User und Healthcheck. compose.yaml mit Caddy und dem Profil asr. compose.dev.yaml mit Reload.
- Prüfe den Drei-Befehle-Ablauf (cp .env.example .env, .env anpassen, docker compose up --build) und den kompletten API-Flow per curl über HTTPS.
- Prüfe README und .env.example gegen den tatsächlichen Stand und korrigiere sie.

Aktualisiere die Roadmap und committe mit der Message "backend10: retention, ops, production image".
```

---

## Frontend

Ab hier muss das Backend lokal laufen (`AUTH_MODE=dev`, `DEV_USERS=alice:alice,bob:bob`).

### frontend01

```text
Starte Phase frontend01 gemäß AGENTS.md.
Lies zuerst frontend/AGENTS.md, docs/architecture.md (§2.1) und den Abschnitt frontend01 in docs/roadmap-frontend.md.

Besonders wichtig:
- Verwende aktuelle stabile Versionen: React 19, Vite, Tailwind v4 über @tailwindcss/vite, Biome statt ESLint/Prettier.
- npm run gen:api erzeugt src/lib/api-types.ts aus dem laufenden Backend. Keine handgeschriebenen API-Typen.
- Der PWA-Service-Worker darf /api niemals cachen.
- Lege die Scripts lint, typecheck, test und build in package.json an.
- Öffne die App im Browser und prüfe, dass sie lädt und der Proxy zu /api/health funktioniert.

Aktualisiere die Roadmap und committe mit der Message "frontend01: PWA skeleton".
```

### frontend02

```text
Starte Phase frontend02 gemäß AGENTS.md.
Lies zuerst frontend/AGENTS.md (vor allem „Design“) und den Abschnitt frontend02 in docs/roadmap-frontend.md.

Das ist die wichtigste Design-Phase. Die App soll hochwertig, eigenständig und lebendig wirken: Aurora-Verlauf, tiefe dunkle Flächen, weiche farbige Schatten und flüssige Motion. Sie darf nicht nach Standard-Template aussehen.
- Setze die Tokens exakt aus frontend/AGENTS.md um, in Dark (Default) und Light.
- Baue alle Komponenten der Roadmap und die Demo-Route /_ui.
- Prüfe /_ui im Browser bei 375 px und auf Desktop, jeweils in Dark und Light. Mach Screenshots, beurteile sie kritisch und iteriere, bis es richtig gut aussieht.
- Achte auf prefers-reduced-motion, sichtbaren Fokus und Kontrast AA.

Aktualisiere die Roadmap und committe mit der Message "frontend02: design system & motion".
```

### frontend03

```text
Starte Phase frontend03 gemäß AGENTS.md.
Lies zuerst frontend/AGENTS.md und den Abschnitt frontend03 in docs/roadmap-frontend.md.

Besonders wichtig:
- Der Login-Screen ist der erste Eindruck: animierte Wortmarke und Aurora-Hintergrund, alles mit den Komponenten aus frontend02.
- Ein Eingabeformat wie "MANNER\user" wird toleriert.
- Fehlerzustände (falsches Passwort, gesperrt, Server nicht erreichbar) sind klar und freundlich formuliert.
- Teste im Browser mit dem Dev-User alice/alice: Login, Reload, Logout, abgelaufene Session.

Aktualisiere die Roadmap und committe mit der Message "frontend03: login & session".
```

### frontend04

```text
Starte Phase frontend04 gemäß AGENTS.md.
Lies zuerst frontend/AGENTS.md und den Abschnitt frontend04 in docs/roadmap-frontend.md.

Besonders wichtig:
- Gepollt wird nur, solange ein Meeting in Verarbeitung ist.
- Die Liste bleibt auch mit 200+ Meetings flüssig. Lege dafür per API (scripts/upload.sh oder ein kleines Seed-Skript) Testdaten an.
- Empty State, Skeletons, gestaffelte Einblendung, FAB für Aufnahme und Aktion „Datei hochladen“.
- Prüfe im Browser bei 375 px, dass sich die Liste selbst aktualisiert, wenn ein Meeting im Hintergrund fertig wird.

Aktualisiere die Roadmap und committe mit der Message "frontend04: meetings overview".
```

### frontend05

```text
Starte Phase frontend05 gemäß AGENTS.md.
Lies zuerst docs/architecture.md (§2.1, §4 Chunk-Protokoll), frontend/AGENTS.md und den Abschnitt frontend05 in docs/roadmap-frontend.md.

Das ist das Herzstück, und Datenverlust ist nicht akzeptabel:
- Jeder Chunk geht zuerst in IndexedDB und wird erst nach einer 200-Antwort gelöscht.
- Die Uploader-Logik ist ein reines TS-Modul ohne React, mit Vitest-Tests für Reihenfolge, Retry, 409 und Offline.
- Wake Lock, beforeunload, storage.persist() und der Wiederaufnahme-Dialog nach einem Reload.
- Die UI soll begeistern: großer Record-Button mit pulsierender Aura, audio-reaktive Wellenform, Timer, Upload-Status, Live-Transkript per SSE.
- Teste im Browser mit Fake-Mikrofon (Chromium --use-fake-device-for-media-stream): Aufnahme, Netz kurz offline (DevTools), Reload mitten in der Aufnahme. Prüfe danach, dass die Dauer auf dem Server stimmt.
- Den Test am echten iPhone und Android-Gerät mache ich selbst. Gib mir am Ende eine kurze Checkliste dafür.

Aktualisiere die Roadmap und committe mit der Message "frontend05: lossless recorder".
```

### frontend06

```text
Starte Phase frontend06 gemäß AGENTS.md.
Lies zuerst frontend/AGENTS.md und den Abschnitt frontend06 in docs/roadmap-frontend.md.

Besonders wichtig:
- Verwende die Uploader-Logik aus frontend05 wieder, statt einen zweiten Uploader zu bauen.
- 5-MB-Slices. Pause und Wiederaufnahme nach einem Reload setzen an der richtigen Stelle fort.
- Teste im Browser mit einer großen Datei (z. B. per ffmpeg erzeugte 500 MB) inklusive Reload mitten im Upload.

Aktualisiere die Roadmap und committe mit der Message "frontend06: resumable file upload".
```

### frontend07

```text
Starte Phase frontend07 gemäß AGENTS.md.
Lies zuerst frontend/AGENTS.md und den Abschnitt frontend07 in docs/roadmap-frontend.md.

Besonders wichtig:
- Die Status-Timeline aktualisiert sich live per SSE. Bei einem Fehler gibt es den Button „Erneut versuchen“.
- Transkript: virtualisierte Liste, Sprecherfarben, sticky Audio-Player, Klick auf ein Segment springt an die Stelle, das aktuelle Segment ist hervorgehoben.
- Sprecher: Vorschlag mit einem Tap übernehmen, AD-Autocomplete. Umbenennen wirkt sofort überall (Helper src/lib/speakers.ts).
- Teste im Browser mit einem echten Meeting (sample_speech.wav hochladen): App schließen, wieder öffnen, Status korrekt.

Aktualisiere die Roadmap und committe mit der Message "frontend07: meeting detail, transcript, speakers".
```

### frontend08

```text
Starte Phase frontend08 gemäß AGENTS.md.
Lies zuerst docs/architecture.md (§6 Schema), frontend/AGENTS.md und den Abschnitt frontend08 in docs/roadmap-frontend.md.

Besonders wichtig:
- Jeder Eintrag hat Beleg-Chips, die zur Transkriptstelle springen und das Audio abspielen.
- Leere Abschnitte werden ehrlich als „Keine … erkannt“ angezeigt.
- Aktionen: PDF (Web Share, wo verfügbar), Mail (nur wenn mail_enabled), Neu generieren, Kopieren.
- Die Abschnitte blenden beim ersten Anzeigen nacheinander ein.
- Prüfe im Browser bei 375 px mit dem langen Test-Meeting aus backend08 und klicke alle Belege durch.

Aktualisiere die Roadmap und committe mit der Message "frontend08: summary view".
```

### frontend09

```text
Starte Phase frontend09 gemäß AGENTS.md.
Lies zuerst frontend/AGENTS.md und den Abschnitt frontend09 in docs/roadmap-frontend.md.

Besonders wichtig:
- Settings mit Mail-Toggle und dem Bereich „API-Zugänge“: Der Token-Klartext wird nur einmal angezeigt, mit Kopier-Button.
- Install- und Update-Hinweis, Offline-Banner. Eine Aufnahme funktioniert auch offline.
- Lighthouse ≥ 90 in allen Kategorien: Messe es, behebe die Befunde und messe erneut.
- Code-Splitting pro Route, keine unnötigen Abhängigkeiten.
- Die Frontend-Stage im Dockerfile ist final, und docker compose up --build liefert die PWA aus.

Aktualisiere die Roadmap und committe mit der Message "frontend09: settings, PWA polish, quality".
```

---

## Integration

### integration01

```text
Starte Phase integration01 gemäß AGENTS.md.
Lies zuerst README.md, docs/architecture.md (§11) und den Abschnitt integration01 in docs/roadmap-integration.md.

Besonders wichtig:
- Spiele den Ablauf exakt wie ein neuer Nutzer durch: frischer Klon mit --recurse-submodules in einem temporären Verzeichnis, cp .env.example .env, nur die dokumentierten Pflichtwerte setzen, docker compose up --build.
- scripts/smoke.sh muss grün laufen.
- Dokumentiere im README, wie die Caddy-Root-CA exportiert und auf iOS und Android installiert wird.
- Korrigiere jede Stelle im README, die nicht exakt stimmt.

Aktualisiere die Roadmap und committe mit der Message "integration01: full-stack docker & HTTPS".
```

### integration02

```text
Starte Phase integration02 gemäß AGENTS.md.
Lies zuerst den Abschnitt integration02 in docs/roadmap-integration.md.

Besonders wichtig:
- Playwright in e2e/, Mobile-Viewport, Fake-Mikrofon mit sample_speech.wav.
- Alle Szenarien der Roadmap, auch die Sicherheitsszenarien (User B sieht nichts von User A) und das Headless-Client-Szenario mit API-Token und Widerruf.
- Die Tests müssen reproduzierbar sein. Führe sie dreimal hintereinander aus, alle drei Läufe müssen grün sein.
- Lege einen Task in .vscode/tasks.json an und dokumentiere die Tests im README.

Aktualisiere die Roadmap und committe mit der Message "integration02: end-to-end tests".
```

### integration03

```text
Starte Phase integration03 gemäß AGENTS.md.
Lies zuerst den Abschnitt integration03 in docs/roadmap-integration.md.

Diese Phase ist teilweise manuell. Ich führe die Gerätetests und die echte Langzeitaufnahme durch.
1. Erstelle zuerst eine konkrete Test-Checkliste für mich (Gerätematrix, Langzeitaufnahme ≥ 3 h, Störfälle) mit Ergebnisspalten, als Tabelle in den Roadmap-Notizen.
2. Führe alles selbst aus, was automatisierbar ist: Server-Neustart während transcribing, WLK nicht erreichbar → Retry, ein langes synthetisches Meeting end-to-end mit Messung von Speicher, CPU und Laufzeiten.
3. Wenn ich dir meine Ergebnisse und Beispielprotokolle gebe, analysiere sie, passe Prompts in backend/app/prompts/ und Defaults an und begründe jede Änderung.

Aktualisiere die Roadmap. Committe erst, wenn ich meine Ergebnisse geliefert habe, mit der Message "integration03: field & long-run testing".
```

### integration04

```text
Starte Phase integration04 gemäß AGENTS.md.
Lies zuerst docs/vision.md (Abschnitt „Was fertig bedeutet“), docs/architecture.md und den Abschnitt integration04 in docs/roadmap-integration.md.

Besonders wichtig:
- Gründliches Security-Review: Ownership auf allen Routen (Cookie und Token), Cookie-Flags, Security-Header und CSP in Caddy, Größenlimits, LDAP-Escaping, Secrets in Logs/Images/Repo, uv- und npm-Audit. Behebe kritische Punkte und liste den Rest begründet auf.
- Spiele Backup und Restore einmal real durch und dokumentiere es.
- Prüfe jedes v1.0-Kriterium aus vision.md mit einem Nachweis.
- Aktualisiere die Doku final und lege CHANGELOG.md an.

Aktualisiere die Roadmap, committe mit der Message "integration04: hardening & v1.0 release" und setze den Tag v1.0.0 erst nach meiner Bestätigung.
```

---

## ASR (eigener Transkriptionsdienst statt WhisperLiveKit)

Plan und Zielbild: [roadmap-asr.md](roadmap-asr.md). asr01–asr03 ändern Murmur nicht und dürfen parallel zu integration03 laufen; asr04/asr05 erst nach integration03 ✅ oder ausdrücklicher Freigabe. Für alle ASR-Phasen gilt: **`compose.mai.yml` und der WLK-Container auf mai (Port 9020) werden bis zur Löschfreigabe in asr05 nicht angefasst**, der neue Dienst läuft auf mai als eigenes Compose-Projekt auf Port 9022. SSH: `ssh root@mai.manner.local`. **In jeder ASR-Phase gilt der Qualitätsmaßstab aus der Roadmap:** murmur-asr wird auf denselben Dateien gegen WLK gemessen und darf in keiner Kennzahl schlechter sein; die Tabelle „murmur-asr vs. WLK“ gehört in die Notizen.

### asr01

```text
Starte Phase asr01 gemäß AGENTS.md.
Lies zuerst docs/roadmap-asr.md komplett (Warum, Zielbild, asr01) und docs/whisperlivekit.md (Abschnitt „Mehr als 4 Sprecher“).

Das ist ein Spike, kein Produktcode:
- Recherchiere zuerst den aktuellen Stand von pyannote.audio (Pipeline, Lizenz, gated Modelle, Torch-/Python-Kompatibilität) und faster-whisper. Entscheide die Pipeline mit Begründung.
- Baue auf mai einen Wegwerf-Container (eigenes Compose-Projekt, nicht in /root/code/WhisperLiveKit ändern außer lesen; den HF-Token aus .env.diart darfst du wiederverwenden, gib ihn nie aus).
- Es gibt keine echten Meeting-Aufnahmen. Erzeuge alle Testdaten selbst mit lokalem Open-Source-TTS (z. B. Piper) und baue Generator und Auswertung wie in der Roadmap beschrieben (asr/testdata/make_meeting.py, score.py, Wahrheitsdatei, Hall/Rauschen/Überlappungen, de/en/fr, 2–8 Sprecher, eine 1–3-h-Datei). Echte Stimmen nur: backend/tests/fixtures/tts_meeting.ogg und C:\Users\dkohsyk\Downloads\sample_speech.wav (englischer Dialog, nicht committen).
- Miss gegen WLK/Sortformer auf Port 9020 (nur Anfragen, keine Änderungen): Sprecher, Sprecherwechsel, Textmenge, Laufzeit, GPU-Spitze, RAM, mit max_speakers 4/8/auto.
- Prüfe die Spracherkennung mit deutschen, englischen und französischen Aufnahmen, auch mit 20 s Stille am Anfang: richtige Sprache, kein übersetzter Text. Prüfe die Live-Machbarkeit (VAD + Embedding + Online-Clustering).
- Ergebnis als Tabelle in die Roadmap-Notizen, Entscheidung weiter/abbrechen in architecture.md §14. Zeig mir das Ergebnis, bevor du die Phase abschließt.

Räume am Ende die Test-Container auf mai auf (Images notieren, nicht löschen ohne Rückfrage). Committe mit der Message "asr01: spike faster-whisper + pyannote".
```

### asr02

```text
Starte Phase asr02 gemäß AGENTS.md.
Lies zuerst docs/roadmap-asr.md (Zielbild, API, Verfahren, Konfiguration, asr02) und die Spike-Ergebnisse unter asr01.

Besonders wichtig:
- Nur das Nötigste: GET /health und POST /v1/transcribe. Keine Endpunkte, Backends oder Optionen, die Murmur nicht nutzt.
- asr/ ist ein eigenständiges uv-Projekt mit eigenem Dockerfile und compose.yaml. Lege asr/AGENTS.md an (Stack, Befehle, Regeln analog backend/AGENTS.md: Englisch im Code, Konfiguration nur in config.py, keine Transkriptinhalte auf INFO, Subprozesse nie über eine Shell).
- Wort→Sprecher-Zuordnung und Segmentbildung sind reine Funktionen mit gründlichen Unit-Tests. API-Tests laufen mit Fake-Modellen ohne GPU.
- Client-Disconnect bricht den Job ab, Temp-Dateien werden immer gelöscht, ein GPU-Job zur Zeit.
- Lösche asr/spike/ komplett; asr/testdata/ (Generator, Auswertung) bleibt und prüft das Deployment.

Deploye auf mai:9022 und prüfe mit curl gegen tts_meeting.ogg, die 8-Sprecher-Datei und eine ≥ 1-h-Datei (Laufzeit, GPU-Spitze, Image-Größe). Aktualisiere die Roadmap und committe mit der Message "asr02: murmur-asr batch transcription".
```

### asr03

```text
Starte Phase asr03 gemäß AGENTS.md.
Lies zuerst docs/roadmap-asr.md (API WS /v1/live, Verfahren „Live“, asr03), asr/AGENTS.md und backend/app/live.py, damit das Nachrichtenmodell zu Murmurs Live-Bridge passt.

Besonders wichtig:
- Gleiches Modell wie heute: Der Server sendet nach jeder Änderung den vollständigen Stand (segments + buffer), am Ende "done". Sprecher live über Embedding + Online-Clustering mit ASR_MAX_SPEAKERS.
- Live hat Vorrang vor Batch auf der GPU. Mehrere Live-Sessions gleichzeitig müssen funktionieren.
- Kein Leck bei Abbruch: ffmpeg-Prozess, Tasks und Puffer werden freigegeben. Teste das.
- Schreib ein kleines Testskript, das eine Datei in 3-s-WebM-Chunks im Echtzeittakt sendet wie die PWA, und prüfe damit auf mai:9022, auch parallel zu einem Batch-Job.

Aktualisiere die Roadmap und committe mit der Message "asr03: murmur-asr live preview".
```

### asr04

```text
Starte Phase asr04 gemäß AGENTS.md.
Lies zuerst docs/roadmap-asr.md („Änderungen in Murmur“, asr04), docs/architecture.md (§1, §5, §12, §14), backend/app/wlk.py, backend/app/live.py und backend/app/worker.py.

Besonders wichtig:
- Prüfe, dass integration03 ✅ ist. Falls nicht, frag mich, bevor du Murmur änderst.
- Keine Funktion darf verloren gehen: finales Transkript mit Sprechern und Sprache, Fortschrittsanzeige, Live-Vorschau mit Sprechern und degraded-Zustand, Health-Check, Retries, „keine Sprache erkannt“.
- WLK_BASE_URL/WLK_LANGUAGE bleiben als Aliase lesbar. Das Umbenennen des Health-Felds wlk → asr kommt als Eintrag in architecture.md §14.
- Drosselung, Backpressure und die Neuanforderung verdächtiger Transkripte fallen weg. Lösche den Code, statt ihn auszukommentieren.
- fake_wlk.py wird zu fake_asr.py (Batch + Live); alle Tests und e2e/stack.py umstellen.
- Teste selbst: Backend-DoD, npm run e2e, scripts/smoke.sh gegen mai:9022. Die Live-Aufnahme am Handy mache ich; gib mir dafür eine kurze Checkliste.

Aktualisiere Roadmap und Doku und committe mit der Message "asr04: switch Murmur to murmur-asr".
```

### asr05

```text
Starte Phase asr05 gemäß AGENTS.md.
Lies zuerst docs/roadmap-asr.md (asr05) und die Notizen von asr01–asr04.

Besonders wichtig:
- Compose-Profil asr baut asr/ statt des Submoduls. Entferne das Submodul external/WhisperLiveKit sauber (.gitmodules, git rm, Hinweise in README/AGENTS.md).
- docs/whisperlivekit.md wird durch docs/asr.md ersetzt, mit Messwerten aus den Vorphasen. README, docs/development.md, docs/deployment.md, scripts/smoke.sh, AGENTS.md (Root und backend) und CHANGELOG.md aktualisieren.
- Prüfe einen frischen Klon ohne Submodule mit docker compose up --build.
- Es gibt keinen Parallelbetrieb: Murmur wird direkt auf murmur-asr umgestellt, WLK nur gestoppt. Dokumentiere vorher den Rückweg (altes Murmur-Image + WLK-Container). Die ersten echten Meetings danach prüfen wir gemeinsam mit Stichproben zum Gegenhören.
- Ziel ist, WLK vollständig zu löschen, im Repo und auf mai. Die Umstellung des Produktivbetriebs und das Löschen auf mai (Container, Images, Volumes, /root/code/WhisperLiveKit) machst du jeweils erst nach meiner ausdrücklichen Freigabe. Zeig mir vorher die Befehle.

Aktualisiere die Roadmap und committe mit der Message "asr05: murmur-asr is the default, remove WhisperLiveKit".
```

---

## Hilfs-Prompts

**Phase nicht fertig geworden** (neue Session):

```text
Phase <ID> ist laut docs/roadmap-*.md noch nicht abgeschlossen (Status 🟨). Lies AGENTS.md, die Roadmap-Notizen und git log/git status, um den Stand zu verstehen. Mach dann mit den offenen Punkten weiter, bis die Definition of Done erfüllt ist.
```

**Review nach einem Block** (optional nach backend10 und frontend09):

```text
Mach ein Review des gesamten <backend|frontend>-Codes gegen AGENTS.md, <backend|frontend>/AGENTS.md und docs/architecture.md. Prüfe Korrektheit, Sicherheit (Ownership!), Abweichungen von der Architektur, unnötige Komplexität sowie Code und Kommentare, die nicht Englisch sind. Liste die Befunde nach Schwere sortiert und ändere noch nichts.
```

**Bug melden:**

```text
Bug: <was passiert, was erwartet, Schritte>. Reproduziere ihn zuerst mit einem fehlschlagenden Test, behebe dann die Ursache (nicht das Symptom) und prüfe, ob andere Aufrufer dasselbe Problem haben. Halte AGENTS.md ein.
```
