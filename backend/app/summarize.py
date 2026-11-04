"""Grounded meeting protocol (docs/architecture.md §6): single pass or map -> (hierarchical) reduce.

"Don't invent" is enforced here in code: every entry must cite existing segment IDs, entries
without a valid citation are dropped (`ground`), whatever the model answers.
"""

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from pydantic import BaseModel
from sqlmodel import Session, col, select

from app import llm
from app.config import get_settings
from app.db import get_engine
from app.models import Meeting, Segment, Summary
from app.speakers import load_transcript

logger = logging.getLogger(__name__)

CHUNK_FRACTION = 0.6  # map chunks use this share of the input budget (architecture.md §6)
OVERLAP_S = 120  # neighbouring chunks share up to this much transcript time ...
MAX_OVERLAP_SHARE = 0.25  # ... but never more than this share of a chunk's tokens
TOKEN_SAFETY = 1.2  # the tokenizer is an estimate for non-OpenAI models: count 20 % more
SLACK_TOKENS = 300  # message framing, speaker list, section header
MAX_LINE_CHARS = 4000  # one runaway segment must not blow the budget on its own
MAX_TITLE_LEN = 80
MAX_OWNER_LEN = 100
# the title `POST /meetings` gives a meeting without one: only such titles are replaced
DEFAULT_TITLE_RE = re.compile(r"Meeting \d{2}\.\d{2}\.\d{4} \d{2}:\d{2}")
_REF_RE = re.compile(r"\[?S(\d{1,6})\]?")
_OWNER_SPEAKER_RE = re.compile(r"@(\w+)")
_WORD_RE = re.compile(r"\w+")
ENTRY_FIELDS = ("topics", "decisions", "tasks", "open_points", "next_steps")

Report = Callable[[float, str], Awaitable[None]]


# --- schema (architecture.md §6 "Schema summary.content") ------------------------------------


class Topic(BaseModel):
    title: str
    summary: str = ""
    refs: list[str] = []


class Item(BaseModel):
    text: str
    refs: list[str] = []


class Task(Item):
    owner: str | None = None
    due: str | None = None


class Partial(BaseModel):
    """What the map step extracts from one section."""

    topics: list[Topic] = []
    decisions: list[Item] = []
    tasks: list[Task] = []
    open_points: list[Item] = []
    next_steps: list[Item] = []


class SummaryContent(Partial):
    title: str = ""
    summary: str = ""


# --- transcript formatting & token budget -----------------------------------------------------


def clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def segment_id(idx: int) -> str:
    return f"S{idx:04d}"


@dataclass(frozen=True)
class Line:
    id: str
    start_s: float
    end_s: float
    text: str  # the formatted line `[S0042 00:12:03 A] …`
    body: str = ""  # the spoken words only (no ID/time), as evidence for `due`


def format_lines(segments: list[Segment]) -> list[Line]:
    """One line per segment; the text is forced to one line so it cannot fake another segment."""
    out = []
    for seg in segments:
        sid = segment_id(seg.idx)
        text = " ".join(seg.text.split())[:MAX_LINE_CHARS]
        head = f"[{sid} {clock(seg.start_s)} {seg.speaker or '?'}]"
        out.append(Line(sid, seg.start_s, seg.end_s, f"{head} {text}", text))
    return out


def count_tokens(text: str) -> int:
    return int(llm.count_tokens(text) * TOKEN_SAFETY) + 1


def system_prompt(name: str) -> str:
    rules = llm.load_prompt("summary_common")
    text = llm.load_prompt(name).replace("{common}", rules)
    return text.replace("{language}", get_settings().summary_language)


def input_budget(system: str) -> int:
    """Tokens left for the user message once the answer and the system prompt are reserved."""
    s = get_settings()
    budget = s.llm_context_tokens - s.llm_max_output_tokens - count_tokens(system) - SLACK_TOKENS
    if budget < 1:
        raise ValueError(
            "LLM_CONTEXT_TOKENS is too small for the prompt plus LLM_MAX_OUTPUT_TOKENS"
        )
    return budget


def chunk_lines(
    lines: list[Line], tokens: list[int], target: int, overlap_s: float = OVERLAP_S
) -> list[list[Line]]:
    """Cut at segment borders into chunks of at most `target` tokens (a lone, larger segment is
    its own chunk). Consecutive chunks overlap by up to `overlap_s` seconds, capped by tokens,
    so a topic spanning a border is seen whole by one of them. Always makes progress.
    """
    chunks: list[list[Line]] = []
    i, n = 0, len(lines)
    while True:
        j, used = i, 0
        while j < n and (j == i or used + tokens[j] <= target):
            used += tokens[j]
            j += 1
        chunks.append(lines[i:j])
        if j >= n:
            return chunks
        cut = lines[j - 1].end_s - overlap_s
        by_time = i + 1
        while by_time < j and lines[by_time].start_s < cut:
            by_time += 1
        by_tokens, shared = j, 0
        while by_tokens - 1 > i and shared + tokens[by_tokens - 1] <= target * MAX_OVERLAP_SHARE:
            by_tokens -= 1
            shared += tokens[by_tokens]
        i = max(by_time, by_tokens, i + 1)


# --- grounding: the code-level "don't invent" -------------------------------------------------


def _canonical_refs(refs: list[str], valid: set[str]) -> list[str]:
    """`S12` / `[S0012]` -> `S0012`; keeps only IDs in `valid`, de-duplicated, in order."""
    out: dict[str, None] = {}
    for ref in refs:
        m = _REF_RE.fullmatch(str(ref).strip().upper())
        if m and (sid := segment_id(int(m.group(1)))) in valid:
            out[sid] = None
    return list(out)


def _clean_owner(
    owner: str | None,
    labels: set[str],
    refs: list[str],
    texts: dict[str, str] | None,
    known: set[str] | None,
) -> str | None:
    """Speakers only as `@A` of a real label (an invented `@Z` becomes null). A plain name must
    be backed like a deadline: spoken in the cited segments, or an owner of a merged input."""
    owner = " ".join((owner or "").split())[:MAX_OWNER_LEN]
    if m := _OWNER_SPEAKER_RE.fullmatch(owner):
        return owner if m.group(1) in labels else None
    if owner in labels:  # model wrote `B` instead of `@B`
        return f"@{owner}"
    if owner and not _backed(owner, refs, texts, known):
        logger.info("Dropping an owner name not found in the cited segments")
        return None
    return owner or None


def _backed(
    value: str, refs: list[str], texts: dict[str, str] | None, known: set[str] | None
) -> bool:
    if known is not None:
        return value.casefold() in known
    if texts is None:
        return True
    spoken = {w.casefold() for ref in refs for w in _WORD_RE.findall(texts.get(ref, ""))}
    return all(w.casefold() in spoken for w in _WORD_RE.findall(value))


def ground[T: Partial](
    content: T,
    valid: set[str],
    labels: set[str],
    texts: dict[str, str] | None = None,
    known_dues: set[str] | None = None,
    known_owners: set[str] | None = None,
) -> tuple[T, int]:
    """Drop every entry without at least one valid segment ID; return (content, dropped count).

    Owners must be real speakers or spoken names; deadlines must be spoken in the cited text.
    """
    dropped, kept = 0, {}
    for name in ENTRY_FIELDS:
        entries = []
        for entry in getattr(content, name):
            refs = _canonical_refs(entry.refs, valid)
            if not refs:
                dropped += 1
                continue
            changes: dict = {"refs": refs}
            if isinstance(entry, Task):
                changes["owner"] = _clean_owner(entry.owner, labels, refs, texts, known_owners)
                due = " ".join((entry.due or "").split())
                if due and not _backed(due, refs, texts, known_dues):
                    logger.info("Dropping a deadline not found in the cited segments")
                    due = ""
                changes["due"] = due or None
            entries.append(entry.model_copy(update=changes))
        kept[name] = entries
    return content.model_copy(update=kept), dropped


def _used_refs(partials: list[Partial]) -> set[str]:
    return {ref for p in partials for f in ENTRY_FIELDS for e in getattr(p, f) for ref in e.refs}


# --- LLM steps ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Section:
    start_s: float
    end_s: float
    part: Partial


def _texts(lines: list[Line]) -> dict[str, str]:
    return {line.id: line.body for line in lines}


def _speaker_line(labels: set[str]) -> str:
    return "Speakers: " + ", ".join(f"@{label}" for label in sorted(labels))


async def _single(lines: list[Line], labels: set[str]) -> tuple[SummaryContent, int]:
    user = f"{_speaker_line(labels)}\n\n" + "\n".join(line.text for line in lines)
    messages = [
        {"role": "system", "content": system_prompt("summary_single")},
        {"role": "user", "content": user},
    ]
    result = await llm.complete_json(messages, SummaryContent)
    return ground(result, {line.id for line in lines}, labels, _texts(lines))


async def _map(chunk: list[Line], labels: set[str], n: int, total: int) -> tuple[Partial, int]:
    header = f"Section {n} of {total}, {clock(chunk[0].start_s)} to {clock(chunk[-1].end_s)}."
    user = f"{header} {_speaker_line(labels)}\n\n" + "\n".join(line.text for line in chunk)
    messages = [
        {"role": "system", "content": system_prompt("summary_map")},
        {"role": "user", "content": user},
    ]
    result = await llm.complete_json(messages, Partial)
    return ground(result, {line.id for line in chunk}, labels, _texts(chunk))


def _sections_json(sections: list[Section]) -> str:
    payload = [
        {"section": n, "from": clock(s.start_s), "to": clock(s.end_s), **s.part.model_dump()}
        for n, s in enumerate(sections, 1)
    ]
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


async def _merge(sections: list[Section], labels: set[str]) -> tuple[SummaryContent, int]:
    messages = [
        {"role": "system", "content": system_prompt("summary_reduce")},
        {"role": "user", "content": f"{_speaker_line(labels)}\n\n{_sections_json(sections)}"},
    ]
    result = await llm.complete_json(messages, SummaryContent)
    # a merge may only cite what its inputs cited, not any segment it fancies
    parts = [s.part for s in sections]
    dues = {task.due.casefold() for p in parts for task in p.tasks if task.due}
    owners = {task.owner.casefold() for p in parts for task in p.tasks if task.owner}
    return ground(result, _used_refs(parts), labels, known_dues=dues, known_owners=owners)


def pack_sections(sizes: list[int], limit: int) -> list[list[int]]:
    """Indices of consecutive sections per merge group: at most `limit` tokens, at least two
    sections (unless only one is left), so every level has fewer sections than the one before.
    """
    groups: list[list[int]] = []
    used = 0
    for idx, size in enumerate(sizes):
        if groups and (len(groups[-1]) < 2 or used + size <= limit):
            groups[-1].append(idx)
            used += size
        else:
            groups.append([idx])
            used = size
    return groups


async def _reduce(
    sections: list[Section], labels: set[str], limit: int, report: Report, base: float
) -> tuple[SummaryContent, int]:
    """Merge until the sections fit one call (hierarchical for very long meetings), then write
    the final protocol. `limit` is the input budget of the reduce prompt."""
    dropped = 0
    while len(sections) > 1:
        sizes = [count_tokens(_sections_json([s])) for s in sections]
        if sum(sizes) <= limit:
            break
        await report(base, "Führe Teilergebnisse zusammen")
        merged = []
        for group in pack_sections(sizes, limit):
            members = [sections[i] for i in group]
            content, lost = await _merge(members, labels)
            dropped += lost
            part = Partial(**content.model_dump(include=set(ENTRY_FIELDS)))
            merged.append(Section(members[0].start_s, members[-1].end_s, part))
            logger.info("Reduced %d sections into one", len(members))
        sections = merged
    await report(base, "Erstelle Protokoll")
    final, lost = await _merge(sections, labels)
    return final, dropped + lost


async def build(lines: list[Line], labels: set[str], report: Report) -> SummaryContent:
    """Single pass if the whole transcript fits the budget, otherwise map -> reduce."""
    tokens = await asyncio.to_thread(lambda: [count_tokens(line.text + "\n") for line in lines])
    if sum(tokens) <= input_budget(system_prompt("summary_single")):
        await report(0.0, "Erstelle Protokoll")
        content, dropped = await _single(lines, labels)
    else:
        target = int(input_budget(system_prompt("summary_map")) * CHUNK_FRACTION)
        chunks = chunk_lines(lines, tokens, target)
        total, dropped, sections = len(chunks), 0, []
        for n, chunk in enumerate(chunks, 1):
            await report((n - 1) / (total + 1), f"Fasse Abschnitt {n}/{total} zusammen")
            part, lost = await _map(chunk, labels, n, total)
            dropped += lost
            sections.append(Section(chunk[0].start_s, chunk[-1].end_s, part))
        reduce_limit = input_budget(system_prompt("summary_reduce"))
        content, lost = await _reduce(sections, labels, reduce_limit, report, total / (total + 1))
        dropped += lost
        logger.info("Summary built from %d chunks", total)
    if dropped:
        logger.info("Dropped %d summary entries without a valid segment reference", dropped)
    return content


# --- persistence -------------------------------------------------------------------------------


def _store(meeting_id: str, content: SummaryContent) -> int:
    """Save as the next version; adopt the generated title if the user never set one."""
    with Session(get_engine()) as db:
        meeting = db.get(Meeting, meeting_id)
        if meeting is None:  # deleted while the job ran
            return 0
        latest = db.exec(
            select(Summary.version)
            .where(Summary.meeting_id == meeting_id)
            .order_by(col(Summary.version).desc())
        ).first()
        version = (latest or 0) + 1
        db.add(
            Summary(
                meeting_id=meeting_id,
                version=version,
                model=get_settings().llm_model,
                content=content.model_dump(),
            )
        )
        title = " ".join(content.title.split())[:MAX_TITLE_LEN]
        if title and DEFAULT_TITLE_RE.fullmatch(meeting.title):
            meeting.title = title
            db.add(meeting)
        db.commit()
        return version


async def summarize(meeting_id: str, report: Report) -> int:
    """Generate and store a new summary version; returns its number (0 if the meeting is gone)."""
    segments, labels = await asyncio.to_thread(load_transcript, meeting_id)
    if not segments:
        raise ValueError("meeting has no transcript")
    content = await build(format_lines(segments), labels, report)
    return await asyncio.to_thread(_store, meeting_id, content)
