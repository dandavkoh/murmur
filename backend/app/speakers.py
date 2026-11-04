"""Speaker name suggestions (docs/architecture.md §6): evidence from the transcript only."""

import asyncio
import logging
import re

from pydantic import BaseModel
from sqlmodel import Session, col, select

from app import llm
from app.config import get_settings
from app.db import get_engine
from app.models import Segment, Speaker

logger = logging.getLogger(__name__)

MAX_NAME_LEN = 100
MAX_REASON_LEN = 300
MIN_NAME_LEN = 2
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def clean_name(raw: str | None) -> str | None:
    """Single-line display name, or None if blank. Raises ValueError for unusable input.

    Names end up in prompts, PDF and mail headers, so whitespace is collapsed and control
    characters are refused.
    """
    name = " ".join((raw or "").split())
    if _CONTROL_RE.search(name):
        raise ValueError("control characters are not allowed in names")
    if len(name) > MAX_NAME_LEN:
        raise ValueError(f"name longer than {MAX_NAME_LEN} characters")
    return name or None


def _in_transcript(name: str, transcript: str) -> bool:
    """Every word of the name occurs as a whole word (no 'Al' inside 'also')."""
    return all(re.search(rf"\b{re.escape(tok)}\b", transcript, re.I) for tok in name.split())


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
        text = " ".join(seg.text.split())  # one line: a segment cannot fake a `[B]` line
        line = f"[{seg.speaker or '?'}] {text}"
        used += len(line) + 1
        if used > budget:
            break
        lines.append(line)
    return "\n".join(lines)


def _clean(
    result: Suggestions, labels: set[str], transcript: str
) -> dict[str, tuple[str | None, str | None]]:
    """label -> (name, reason). Drops unknown labels and names the transcript never contains."""
    out = {}
    for item in result.speakers:
        if item.label not in labels:
            continue
        try:
            name = clean_name(item.suggested_name)
        except ValueError:
            name = None
        # code-enforced "don't invent": the name must really occur in the transcript
        if name and (
            len(name) < MIN_NAME_LEN or name in labels or not _in_transcript(name, transcript)
        ):
            logger.warning("Dropping suggested name not found in transcript (label %s)", item.label)
            name = None
        reason = " ".join(item.reason.split())[:MAX_REASON_LEN]
        out[item.label] = (name, reason or None) if name else (None, reason or None)
    return out


def load_transcript(meeting_id: str) -> tuple[list[Segment], set[str]]:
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
    segments, labels = await asyncio.to_thread(load_transcript, meeting_id)
    if not labels:
        return
    transcript = _transcript(segments)
    if not transcript:
        return
    messages = [
        {"role": "system", "content": llm.load_prompt("speakers")},
        {"role": "user", "content": f"Labels: {', '.join(sorted(labels))}\n\n{transcript}"},
    ]
    result = await llm.complete_json(messages, Suggestions)
    await asyncio.to_thread(_store, meeting_id, _clean(result, labels, transcript))
