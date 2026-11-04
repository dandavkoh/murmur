"""Protocol as PDF (architecture.md §9): Jinja2 template + WeasyPrint, cached under DATA_DIR/pdf.

The cache file name carries a digest of the rendered HTML, so a new summary version, a renamed
speaker, a changed title or an edited template simply produce a new file (no invalidation hooks).
"""

import hashlib
import os
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlmodel import Session, col, select

from app import storage, summarize
from app.config import get_settings
from app.db import get_engine
from app.models import Meeting, Segment, Speaker, Summary

TEMPLATES = Path(__file__).parent / "templates"
LOCAL_TZ = ZoneInfo("Europe/Berlin")  # ponytail: one company timezone; make it a setting if needed
# eight well-distinguishable tones, picked by label (frontend/AGENTS.md "Sprecherfarben")
SPEAKER_COLORS = (
    "#7C3AED", "#DB2777", "#EA580C", "#059669", "#2563EB", "#CA8A04", "#0891B2", "#9333EA",
)  # fmt: skip
_MENTION_RE = re.compile(r"@(\w+)")

_env = Environment(
    loader=FileSystemLoader(TEMPLATES),
    autoescape=select_autoescape(["html"]),
    trim_blocks=True,
    lstrip_blocks=True,
)


@dataclass(frozen=True)
class Person:
    label: str
    name: str
    color: str


@dataclass(frozen=True)
class Row:
    time: str
    who: Person | None
    text: str


@dataclass(frozen=True)
class Report:
    """Everything a document about one protocol version shows; speakers already resolved."""

    meeting_id: str
    version: int
    title: str
    date: str
    duration: str
    people: list[Person]
    summary: str
    topics: list[dict]
    decisions: list[str]
    tasks: list[dict]
    open_points: list[str]
    next_steps: list[str]
    transcript: list[Row] = field(default_factory=list)


def format_date(moment: datetime) -> str:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(LOCAL_TZ).strftime("%d.%m.%Y, %H:%M Uhr")


def format_duration(seconds: float | None) -> str:
    if not seconds:
        return ""
    minutes = round(seconds / 60)
    if minutes < 1:
        return "< 1 min"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes:02d} min" if hours else f"{minutes} min"


def load_report(meeting_id: str) -> Report | None:
    """Latest protocol of a meeting, or None while there is none."""
    with Session(get_engine()) as db:
        meeting = db.get(Meeting, meeting_id)
        latest = db.exec(
            select(Summary)
            .where(Summary.meeting_id == meeting_id)
            .order_by(col(Summary.version).desc())
        ).first()
        if meeting is None or latest is None:
            return None
        speakers = db.exec(
            select(Speaker).where(Speaker.meeting_id == meeting_id).order_by(col(Speaker.label))
        ).all()
        segments = (
            db.exec(
                select(Segment).where(Segment.meeting_id == meeting_id).order_by(col(Segment.idx))
            ).all()
            if get_settings().pdf_include_transcript
            else []
        )
    people = {
        sp.label: Person(
            sp.label,
            sp.name or f"Sprecher {sp.label}",
            SPEAKER_COLORS[i % len(SPEAKER_COLORS)],
        )
        for i, sp in enumerate(speakers)
    }

    def named(text: str | None) -> str:
        """`@A` -> the speaker's name (labels that do not exist stay as they are)."""
        return _MENTION_RE.sub(lambda m: people[m[1]].name if m[1] in people else m[0], text or "")

    content = summarize.SummaryContent.model_validate(latest.content)
    return Report(
        meeting_id=meeting_id,
        version=latest.version,
        title=meeting.title,
        date=format_date(meeting.created_at),
        duration=format_duration(meeting.duration_s),
        people=list(people.values()),
        summary=named(content.summary),
        topics=[{"title": named(t.title), "summary": named(t.summary)} for t in content.topics],
        decisions=[named(d.text) for d in content.decisions],
        tasks=[
            {"text": named(t.text), "owner": named(t.owner) or None, "due": t.due}
            for t in content.tasks
        ],
        open_points=[named(o.text) for o in content.open_points],
        next_steps=[named(n.text) for n in content.next_steps],
        transcript=[
            Row(summarize.clock(s.start_s), people.get(s.speaker or ""), s.text) for s in segments
        ],
    )


def render_html(report: Report) -> str:
    return _env.get_template("summary.html").render(r=report)


def get_pdf(report: Report) -> Path:
    """Cached PDF for this report, rendered first if needed. Blocking: run in a thread."""
    html = render_html(report)
    css = (TEMPLATES / "summary.css").read_text(encoding="utf-8")
    digest = hashlib.sha256((html + css).encode()).hexdigest()[:16]
    path = storage.pdf_path(report.meeting_id, report.version, digest)
    if path.exists():
        return path
    from weasyprint import HTML  # lazy: needs system libraries (pango), see Dockerfile

    data = HTML(string=html, base_url=str(TEMPLATES) + os.sep).write_pdf()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{uuid.uuid4().hex}.tmp")
    tmp.write_bytes(data)
    tmp.replace(path)  # atomic: a reader never sees half a file
    storage.drop_stale_pdfs(report.meeting_id, path)
    return path


def file_name(report: Report) -> str:
    slug = re.sub(r"[^\w\- ]+", "", report.title).strip().replace(" ", "-") or "protokoll"
    return f"{slug[:80]}.pdf"
