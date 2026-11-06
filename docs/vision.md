# Vision – Murmur

> **Ein Tipp aufs Handy, und am Ende des Termins liegt ein sauberes, faktentreues Protokoll im Postfach.**

## Das Problem

In Terminen der Geschäftsführung, in Kundengesprächen oder Teamrunden wird viel entschieden und vereinbart, aber selten gut dokumentiert. Protokolle schreibt man von Hand und hinterher, sie sind lückenhaft, und wer was bis wann erledigen soll, geht verloren. Cloud-Dienste für Meeting-Zusammenfassungen kommen nicht in Frage: Die Inhalte sind vertraulich und sollen das Unternehmen nicht verlassen.

## Die Lösung

**Murmur** ist eine schicke, mobile Web-App (PWA). Man startet sie auf dem Smartphone, legt das Gerät auf den Tisch und drückt auf Aufnahme. Danach:

1. wird das Gespräch **on-premises** transkribiert (eigener Dienst murmur-asr auf eigener GPU),
2. werden Sprecher erkannt und **Namen zugeordnet**,
3. erstellt ein **LLM im eigenen Netz** ein strukturiertes Protokoll:
   - Zusammenfassung
   - Beschlüsse
   - Aufgaben (wer, was, bis wann, sofern genannt)
   - offene Punkte
   - nächste Schritte
4. kommt das Ergebnis auf Wunsch als **schön gestaltetes PDF per Mail**.

Alles läuft im Hintergrund auf dem Server weiter. Man kann die App schließen und später den Status ansehen.

## Zielgruppe

| Wer | Typische Situation | Was zählt |
|---|---|---|
| Geschäftsführung | Strategie-, Partner- und Kundentermine | Vertraulichkeit, null Aufwand, verlässliche Beschlusslage |
| Führungskräfte & Teamleiter | Jour fixe, Projektrunden | Aufgaben mit Verantwortlichen, Nachverfolgung |
| Mitarbeitende | Workshops, Interviews, Abstimmungen | Schnelles Nachlesen, Audio-Upload von Aufnahmen |

## Leitprinzipien

1. **Fakten statt Fantasie.** Die Zusammenfassung enthält nur, was im Meeting gesagt wurde. Jeder Beschluss, jede Aufgabe und jeder offene Punkt verweist auf die Transkriptstelle, aus der er stammt. Was nicht belegt ist, kommt nicht ins Protokoll.
2. **Daten bleiben im Haus.** Transkription und LLM laufen standardmäßig on-prem. Externe LLM-APIs (OpenAI, Anthropic, OpenRouter …) lassen sich per Konfiguration anbinden, sind aber eine bewusste Entscheidung des Betreibers.
3. **Jeder sieht nur seins.** Anmeldung mit dem Windows-/AD-Konto. Meetings gehören dem Ersteller, und niemand sonst hat Zugriff, auch nicht über die API.
4. **Robust bei langen Terminen.** Mehrstündige Aufnahmen, wackeliges WLAN und versehentlich geschlossene Tabs dürfen keine Daten kosten.
5. **Mobile first, und schön.** Die App soll man gern benutzen: klare Typografie, warme Farbverläufe, flüssige Animationen und eine Bedienung, die einhändig funktioniert.
6. **Einfach zu betreiben.** `cp .env.example .env`, `nano .env`, `docker compose up --build`. Keine Cluster, keine Queues, keine zusätzliche Datenbank-Infrastruktur.
7. **Generisch statt Sonderlogik.** LLM-Anbieter werden über LiteLLM und Konfiguration gewechselt, nicht über Code.
8. **API first.** Die PWA ist nur ein Weg hinein. Dieselbe, dokumentierte API steht anderen Tools offen: einem Raspberry Pi mit Raummikrofon, einem Sync-Skript fürs Diktiergerät oder einem Export aus Teams. Solche Clients baut dieses Projekt nicht, aber es ermöglicht sie.

## Kern-User-Journey

```
Login (AD) ─► Startseite: meine Meetings ─► [● Aufnahme]
                                             │  Timer, Pegel, Live-Transkript
                                             ▼
                                         [■ Stopp]
                                             │  App darf geschlossen werden
                                             ▼
                     Server: Transkription ─► Sprecher-Vorschläge ─► Zusammenfassung ─► (Mail mit PDF)
                                             │
                                             ▼
                     Meeting-Detail: Status, Sprecher benennen, Protokoll, Transkript, Audio
```

Alternativ lädt man eine **vorhandene Audiodatei hoch**, etwa vom Diktiergerät oder aus einem Teams-Export. Danach läuft dieselbe Pipeline.

## Was „fertig“ (v1.0) bedeutet

- Live-Aufnahme bis mindestens **4 Stunden** auf iOS und Android, ohne Datenverlust bei Netzabbrüchen.
- Upload von Audiodateien bis 2 GB, wiederaufnehmbar.
- Transkript mit Sprechertrennung, Sprecher umbenennbar, Namensvorschläge durch das LLM.
- Strukturiertes Protokoll mit Quellenverweisen auf das Transkript.
- PDF-Export und optionaler Mailversand nach Abschluss.
- Übersicht aller eigenen Meetings inklusive Suche und Status.
- Automatische Löschung von Audiodateien nach konfigurierbarer Frist.
- Betrieb als Docker-Compose-Stack mit HTTPS.

## Bewusst nicht in v1 (Non-Goals)

- Teilen von Meetings mit Kollegen oder Teams-Freigaben
- Kalender-Integration (Outlook/Exchange)
- Native Apps (iOS/Android Store)
- Weitere UI-Sprachen über Englisch und Deutsch hinaus (die UI ist von Anfang an i18n-fähig, Meetings dürfen beliebige Sprachen haben). Backend-Texte, Mails und PDF bleiben vorerst Deutsch
- Echtzeit-Kollaboration und Kommentare
- Admin-Oberfläche (Konfiguration läuft über `.env`)

## Ideen für danach

- Meetings teilen (Lesezugriff für Teilnehmende aus dem AD)
- Volltextsuche und „Frag dein Meeting“ (Q&A über ein oder mehrere Transkripte)
- Aufgaben nach Outlook/Planner exportieren
- Wiederkehrende Meetings verknüpfen („Was wurde letztes Mal beschlossen?“)
- Sprecherprofile, die Stimmen meetingübergreifend wiedererkennen (Opt-in)
- Native Hülle (Capacitor) für echte Hintergrundaufnahme auf iOS
