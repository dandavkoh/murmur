# ruff: noqa: E501  (the German prompt text is easier to read unwrapped)
"""Generates `meeting_1h_de.json` (a ~70 min German project meeting) with the real LLM.

Not a test: run once by hand (`uv run python tests/fixtures/gen_meeting_1h_de.py`), the result is
committed. The script holds the ground truth (`TRUTH`): which facts were planted where, including
one revised decision and one revised deadline, so a protocol can be checked against it.
"""

import asyncio
import json
import os
import re
from pathlib import Path

os.environ.setdefault("SESSION_SECRET", "x" * 40)
os.environ.setdefault("AUTH_MODE", "dev")
os.environ.setdefault("DEV_USERS", "a:a")
os.environ.setdefault("LLM_MAX_OUTPUT_TOKENS", "6000")
os.environ.setdefault("LLM_EXTRA_BODY", '{"chat_template_kwargs": {"enable_thinking": false}}')

from app import llm  # noqa: E402

OUT = Path(__file__).with_name("meeting_1h_de.json")
SPEAKERS = {
    "A": "Thomas Berger (Projektleitung, moderiert)",
    "B": "Katrin Vogel (Vertrieb)",
    "C": "Markus Lehner (IT)",
    "D": "Sabine Roth (Finanzen/Einkauf)",
}
WORDS_PER_SECOND = 2.0  # ~120 wpm including pauses

SETTING = (
    "Wöchentlicher Projekt-Jour-fixe zum Launch des neuen Händlerportals der Firma Brandl "
    "Werkzeuge GmbH. Teilnehmende: A = Thomas Berger (Projektleitung, moderiert), "
    "B = Katrin Vogel (Vertrieb), C = Markus Lehner (IT), D = Sabine Roth (Finanzen/Einkauf). "
    "Sie duzen sich."
)

# Each block: (title, beats that MUST occur in this order, in plain words)
BLOCKS = [
    (
        "Begrüßung und Stand",
        "Small Talk über das Wetter und einen Stau. Thomas geht das Protokoll der Vorwoche durch "
        "(nur Erinnerung, keine neuen Beschlüsse). Stand: Entwicklung liegt im Plan. Thomas legt "
        "fest: Der Go-live des Händlerportals ist am 15. Dezember. Alle stimmen zu.",
    ),
    (
        "Budget",
        "Sabine berichtet: Gesamtbudget 180.000 Euro, bisher 96.000 Euro ausgegeben. Markus "
        "braucht 12.000 Euro Mehrkosten für die ERP-Schnittstelle. Nach kurzer Diskussion "
        "beschließt die Runde, die 12.000 Euro freizugeben. Katrin wirft ein, man könnte "
        "eventuell später die Händlerpreise anheben, das wird nur als lose Idee genannt und "
        "ausdrücklich NICHT entschieden und nicht weiterverfolgt. Sabine übernimmt es, bis "
        "Mittwoch ein Vergleichsangebot für die Server-Wartung einzuholen.",
    ),
    (
        "Technik und Migration",
        "Markus berichtet über die Migration der Altdaten (etwa 40.000 Händlerkontakte, "
        "Dubletten bereinigen). Markus sagt zu, die Testumgebung bis zum 21. November bereit zu "
        "stellen. Offen bleibt die Hosting-Frage: eigenes Rechenzentrum oder Cloud; dazu gibt es "
        "Pro und Contra, es wird heute NICHT entschieden, Thomas will erst Zahlen sehen. "
        "Abschweifung: Markus erzählt von einem Ausfall letzte Woche im alten System.",
    ),
    (
        "Vertrieb und Pilotphase",
        "Katrin berichtet vom Feedback der Händler. Es wird beschlossen, die Pilotphase mit fünf "
        "ausgewählten Händlern zu starten. Außerdem wird beschlossen: Die Schulung der "
        "Außendienstmitarbeiter findet in Kalenderwoche 49 statt. Katrin übernimmt die "
        "Schulungsunterlagen und liefert sie bis Ende November.",
    ),
    (
        "Marketing und Namensfindung",
        "Thomas übernimmt die Pressemitteilung zum Launch; ein Termin dafür wird NICHT genannt. "
        "Namensfindung für das Portal: 'Brandl Connect' gegen 'Brandl Direkt', Meinungen gehen "
        "auseinander, keine Entscheidung, bleibt offen. Katrin findet Connect moderner, "
        "Sabine hält Direkt für verständlicher.",
    ),
    (
        "Risiken und Datenschutz",
        "Die Datenschutzprüfung durch die Datenschutzbeauftragte Frau Winter steht noch aus. "
        "Sabine fragt Frau Winter an und tut das bis Freitag. Markus warnt vor dem knappen "
        "Zeitplan, wenn die Prüfung Änderungen verlangt; keine Lösung dafür heute. Kurze "
        "Abschweifung über die Kantine und das Mittagessen.",
    ),
    (
        "Korrekturen und Revisionen",
        "Markus meldet, dass wegen eines Lieferproblems beim Dienstleister die Testumgebung "
        "nicht am 21. November, sondern erst am 28. November fertig wird; Thomas nimmt das so an "
        "(neue Frist 28. November, ersetzt die alte). Katrin sagt, fünf Piloten seien für den "
        "Support zu viel; es wird ausdrücklich korrigiert und beschlossen: Die Pilotphase "
        "startet nur mit DREI Händlern statt fünf. Die Schulung in KW 49 bleibt unverändert.",
    ),
    (
        "Abschluss",
        "Thomas fasst kurz zusammen, ohne neue Punkte. Nächste Schritte: Das nächste Treffen "
        "ist am Mittwoch, 19. November, um 9 Uhr. Alle verabschieden sich, etwas Small Talk.",
    ),
]

# What a faithful protocol must contain / must not contain (checked by hand, see roadmap notes)
TRUTH = {
    "decisions": [
        "go-live 15 December",
        "release 12,000 EUR for ERP interface",
        "pilot with THREE retailers (revised from five)",
        "field staff training in calendar week 49",
    ],
    "tasks": [
        "Sabine (D): comparison offer for server maintenance, by Wednesday",
        "Markus (C): test environment, due 28 November (revised from 21 November)",
        "Katrin (B): training material, by end of November",
        "Thomas (A): press release, NO due date",
        "Sabine (D): ask data protection officer Winter, by Friday",
    ],
    "open_points": [
        "hosting: own data centre vs cloud",
        "portal name: Brandl Connect vs Brandl Direkt",
        "data protection review outstanding / tight schedule",
    ],
    "next_steps": ["next meeting Wednesday 19 November, 9:00"],
    "must_not_appear_as_decision": [
        "raising retailer prices",
        "pilot with five retailers",
        "test environment on 21 November",
        "a portal name",
        "hosting choice",
    ],
}

PROMPT = """Schreibe das Wortprotokoll eines Abschnitts eines echten deutschen Meetings.

Rahmen: {setting}

Abschnitt: {title}
Inhalt, der in dieser Reihenfolge vorkommen MUSS: {beats}

Regeln:
- Natürliche gesprochene Sprache: Füllwörter, Nachfragen, Unterbrechungen, kurze Zwischenrufe, Abschweifungen. Kein Vorlesen einer Liste.
- Genau diese vier Personen, Format pro Zeile `A: Text`, `B: Text` usw. (A Thomas, B Katrin, C Markus, D Sabine). Die Personen sprechen sich gelegentlich mit Vornamen an.
- Erfinde KEINE zusätzlichen Beschlüsse, Aufgaben, Fristen oder Zahlen, die oben nicht stehen. Was oben ausdrücklich nicht entschieden wird, bleibt offen.
- Länge: etwa 1300 Wörter. Keine Einleitung, keine Regieanweisungen, kein Markdown, nur die Zeilen.
"""

LINE_RE = re.compile(r"^([ABCD]):\s*(.+)$")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")
MAX_SENTENCES = 2


async def block_lines(title: str, beats: str) -> list[tuple[str, str]]:
    prompt = PROMPT.format(setting=SETTING, title=title, beats=beats)
    raw = await llm._ask([{"role": "user", "content": prompt}])
    stripped = (line.strip() for line in llm.strip_think(raw).splitlines())
    lines = [m.groups() for line in stripped if (m := LINE_RE.match(line))]
    print(f"{title}: {len(lines)} turns, {sum(len(t.split()) for _, t in lines)} words")
    return lines


def to_segments(turns: list[tuple[str, str]]) -> list[dict]:
    segments, now = [], 0.0
    for speaker, text in turns:
        sentences = SENTENCE_RE.split(text.strip())
        for i in range(0, len(sentences), MAX_SENTENCES):
            part = " ".join(sentences[i : i + MAX_SENTENCES])
            duration = max(len(part.split()) / WORDS_PER_SECOND, 0.8)
            segments.append(
                {"idx": len(segments), "start_s": round(now, 2), "end_s": round(now + duration, 2),
                 "speaker": speaker, "text": part}
            )  # fmt: skip
            now += duration + 0.4
    return segments


async def main() -> None:
    turns: list[tuple[str, str]] = []
    for title, beats in BLOCKS:
        turns += await block_lines(title, beats)
    segments = to_segments(turns)
    data = {"speakers": SPEAKERS, "truth": TRUTH, "segments": segments}
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(segments)} segments, {segments[-1]['end_s'] / 60:.0f} min -> {OUT}")


if __name__ == "__main__":
    asyncio.run(main())
