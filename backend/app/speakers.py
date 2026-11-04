"""Speaker name suggestions (docs/architecture.md §6): evidence from the transcript only."""

import asyncio
import logging

from pydantic import BaseModel
from sqlmodel import Session, col, select

from app import llm
from app.config import get_settings
from app.db import get_engine
from app.models import Segment, Speaker

logger = logging.getLogger(__name__)

MAX_NAME_LEN = 100
MAX_REASON_LEN = 300
PROMPT_OVERHEAD_TOKENS = 1000
CHARS_PER_TOKEN = 3  # conservative; avoids a token-counter round trip for this small step


class Suggestion(BaseModel):
    label: str
    suggested_name: str | None = None
    reason: str = ""


class Suggestions(BaseModel):
    speakers: list[Suggestion]


def _transcript(segments: list[Segment]) -> str:
    """`[A] text` per segment, cut at the context budget.

    ponytail: names fall mostly early (introductions), so a long meeting is cut at its end;
    upgrade path: pick the segments around name-like tokens instead.
    """
    s = get_settings()
    budget = (
        s.llm_context_tokens - s.llm_max_output_tokens - PROMPT_OVERHEAD_TOKENS
    ) * CHARS_PER_TOKEN
    lines, used = [], 0
    for seg in segments:
        line = f"[{seg.speaker or '?'}] {seg.text.strip()}"
        used += len(line) + 1
        if used > budget:
            break
        lines.append(line)
    return "\n".join(lines)


def _clean(
    result: Suggestions, labels: set[str], transcript: str
) -> dict[str, tuple[str | None, str | None]]:
    """label -> (name, reason). Drops unknown labels and names the transcript never contains."""
    lowered, out = transcript.lower(), {}
    for item in result.speakers:
        if item.label not in labels:
            continue
        name = (item.suggested_name or "").strip()[:MAX_NAME_LEN]
        if name and name.split()[0].lower() not in lowered:  # code-enforced "don't invent"
            logger.warning("Dropping suggested name not found in transcript (label %s)", item.label)
            name = ""
        out[item.label] = (name or None, item.reason.strip()[:MAX_REASON_LEN] or None)
    return out


def _load(meeting_id: str) -> tuple[list[Segment], set[str]]:
    with Session(get_engine()) as db:
        segments = list(
            db.exec(
                select(Segment).where(Segment.meeting_id == meeting_id).order_by(col(Segment.idx))
            )
        )
        labels = set(db.exec(select(Speaker.label).where(Speaker.meeting_id == meeting_id)))
    return segments, labels


def _store(meeting_id: str, found: dict[str, tuple[str | None, str | None]]) -> None:
    """Write suggestions (never `name`: that is the user's); a rerun overwrites older ones."""
    with Session(get_engine()) as db:
        for sp in db.exec(select(Speaker).where(Speaker.meeting_id == meeting_id)):
            name, reason = found.get(sp.label, (None, None))
            sp.suggested_name, sp.suggestion_reason = name, reason
            db.add(sp)
        db.commit()


async def suggest(meeting_id: str) -> None:
    segments, labels = await asyncio.to_thread(_load, meeting_id)
    if not labels:
        return
    transcript = _transcript(segments)
    messages = [
        {"role": "system", "content": llm.load_prompt("speakers")},
        {"role": "user", "content": f"Labels: {', '.join(sorted(labels))}\n\n{transcript}"},
    ]
    result = await llm.complete_json(messages, Suggestions)
    await asyncio.to_thread(_store, meeting_id, _clean(result, labels, transcript))
