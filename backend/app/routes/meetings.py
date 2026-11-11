"""Meetings CRUD, chunked audio ingest (architecture.md §4), finish and audio download."""

import asyncio
import base64
import json
import logging
import weakref
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import update
from sqlmodel import Session, col, or_, select

from app import live, media, storage
from app.config import get_settings
from app.db import get_engine
from app.deps import CurrentUser, OwnedMeeting, ReadableMeeting, SessionDep, is_shared_with
from app.errors import ApiError, error_responses
from app.events import broadcaster
from app.models import (
    AudioPart,
    Job,
    JobKind,
    JobStatus,
    Meeting,
    MeetingShare,
    MeetingSource,
    MeetingStatus,
    Segment,
    User,
    utcnow,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/meetings", tags=["meetings"])

OPEN_STATUSES = (MeetingStatus.recording, MeetingStatus.uploading)
SSE_HEARTBEAT_S = 15
DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200
MAX_TITLE_LEN = 200
# Served as-is; anything else (e.g. MediaRecorder WebM/Opus, which iOS Safari will not play)
# is transcoded to M4A once and cached, like multi-part meetings.
PLAYABLE_EVERYWHERE = {"audio/mp4", "audio/x-m4a", "audio/mpeg", "audio/wav", "audio/x-wav"}

PartIdx = Annotated[int, Path(ge=0)]
Seq = Annotated[int, Path(ge=0)]

# One lock per part serializes concurrent PUTs (check next_seq -> append -> bump next_seq).
# ponytail: single process only (like the whole app, architecture.md §2.2).
_part_locks: weakref.WeakValueDictionary[tuple[str, int], asyncio.Lock] = (
    weakref.WeakValueDictionary()
)


def _part_lock(meeting_id: str, idx: int) -> asyncio.Lock:
    lock = _part_locks.get((meeting_id, idx))
    if lock is None:
        lock = _part_locks[(meeting_id, idx)] = asyncio.Lock()
    return lock


class MeetingCreate(BaseModel):
    source: MeetingSource
    title: str | None = Field(default=None, max_length=MAX_TITLE_LEN)
    mime: str = Field(
        pattern=r"^(audio|video)/[\w.+-]+(;.*)?$",
        examples=["audio/webm;codecs=opus", "audio/wav"],
        description="MIME type of the audio; later parts of the meeting inherit it",
    )


class MeetingPatch(BaseModel):
    title: str = Field(min_length=1, max_length=MAX_TITLE_LEN)


class MeetingOut(BaseModel):
    id: str
    title: str
    source: MeetingSource
    status: MeetingStatus
    status_detail: str | None
    progress: float
    error: str | None
    duration_s: float | None
    language: str | None
    created_at: datetime
    finished_at: datetime | None
    audio_deleted_at: datetime | None
    role: Literal["owner", "viewer"] = Field(
        default="owner",
        description="`viewer`: shared with the caller read-only (no title, speaker or protocol "
        "changes, no retry/delete)",
    )
    owner_name: str | None = Field(
        default=None, description="Display name of the owner; only set when `role` is `viewer`"
    )


def meeting_outs(db: Session, user: User, meetings: list[Meeting]) -> list[MeetingOut]:
    """Meetings as seen by `user`: shared ones carry `role=viewer` and the owner's name."""
    foreign = {m.owner_id for m in meetings if m.owner_id != user.id}
    names = (
        {u.id: u.display_name for u in db.exec(select(User).where(col(User.id).in_(foreign)))}
        if foreign
        else {}
    )
    out = []
    for m in meetings:
        item = MeetingOut.model_validate(m, from_attributes=True)
        if m.owner_id != user.id:
            item = item.model_copy(update={"role": "viewer", "owner_name": names.get(m.owner_id)})
        out.append(item)
    return out


class MeetingPage(BaseModel):
    items: list[MeetingOut]
    next_cursor: str | None = Field(description="Pass as `cursor` for the next page; null at end")


class PartOut(BaseModel):
    part: int
    mime: str
    next_seq: int = Field(description="The next chunk the server expects")
    bytes: int
    closed: bool


class SegmentOut(BaseModel):
    idx: int = Field(description="Segment number; `refs` like `S0042` in the summary point at it")
    start_s: float
    end_s: float
    speaker: str | None = Field(description="Anonymous label (`A`, `B`, …)")
    text: str


class ChunkAck(BaseModel):
    next_seq: int


def _encode_cursor(m: Meeting) -> str:
    return base64.urlsafe_b64encode(f"{m.created_at.isoformat()}|{m.id}".encode()).decode()


def _decode_cursor(cursor: str) -> tuple[datetime, str]:
    try:
        created, _, meeting_id = base64.urlsafe_b64decode(cursor.encode()).decode().partition("|")
        return datetime.fromisoformat(created), meeting_id
    except ValueError as exc:  # also covers binascii.Error and UnicodeDecodeError
        raise ApiError("invalid_cursor", "Ungültiger Cursor.", 422) from exc


def _parts(db: Session, meeting_id: str) -> list[AudioPart]:
    stmt = select(AudioPart).where(AudioPart.meeting_id == meeting_id).order_by(AudioPart.idx)
    return list(db.exec(stmt))


def _part_out(part: AudioPart) -> PartOut:
    return PartOut(
        part=part.idx,
        mime=part.mime,
        next_seq=part.next_seq,
        bytes=part.bytes,
        closed=part.closed,
    )


def _part_file(meeting_id: str, part: AudioPart):  # noqa: ANN202
    return storage.part_path(meeting_id, part.idx, storage.ext_for_mime(part.mime))


# --- CRUD ---------------------------------------------------------------------------------


@router.post("", summary="Create a meeting", response_model=MeetingOut, status_code=201,
             responses=error_responses(401, 422))  # fmt: skip
def create_meeting(body: MeetingCreate, user: CurrentUser, db: SessionDep) -> Meeting:
    now = utcnow()
    title = (body.title or "").strip() or f"Meeting {now.astimezone():%d.%m.%Y %H:%M}"
    live = body.source == MeetingSource.live
    meeting = Meeting(
        owner_id=user.id,
        title=title,
        source=body.source,
        status=MeetingStatus.recording if live else MeetingStatus.uploading,
        created_at=now,
    )
    db.add(meeting)
    db.flush()  # no ORM relationship: the FK parent must be inserted before the part
    db.add(AudioPart(meeting_id=meeting.id, idx=0, mime=body.mime))
    db.commit()
    db.refresh(meeting)
    return meeting


@router.get(
    "",
    summary="List own and shared meetings, newest first",
    response_model=MeetingPage,
    responses=error_responses(401, 422),
)
def list_meetings(
    user: CurrentUser,
    db: SessionDep,
    q: Annotated[str | None, Query(description="Substring of the title")] = None,
    cursor: Annotated[str | None, Query(description="`next_cursor` of the previous page")] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
) -> MeetingPage:
    visible = Meeting.owner_id == user.id
    if get_settings().sharing_enabled:
        shared = select(MeetingShare.meeting_id).where(MeetingShare.user_id == user.id)
        visible = or_(visible, col(Meeting.id).in_(shared))
    stmt = select(Meeting).where(visible)
    if q and q.strip():
        escaped = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(col(Meeting.title).ilike(f"%{escaped}%", escape="\\"))
    if cursor:
        created, last_id = _decode_cursor(cursor)
        stmt = stmt.where(
            or_(
                col(Meeting.created_at) < created,
                (col(Meeting.created_at) == created) & (col(Meeting.id) < last_id),
            )
        )
    newest_first = stmt.order_by(col(Meeting.created_at).desc(), col(Meeting.id).desc())
    rows = list(db.exec(newest_first.limit(limit + 1)))
    items = rows[:limit]
    return MeetingPage(
        items=meeting_outs(db, user, items),
        next_cursor=_encode_cursor(items[-1]) if len(rows) > limit else None,
    )


@router.get("/{meeting_id}", summary="Meeting detail", response_model=MeetingOut,
            responses=error_responses(401, 404))  # fmt: skip
def get_meeting(meeting: ReadableMeeting, user: CurrentUser, db: SessionDep) -> MeetingOut:
    return meeting_outs(db, user, [meeting])[0]


@router.patch("/{meeting_id}", summary="Change the title", response_model=MeetingOut,
              responses=error_responses(401, 404, 422))  # fmt: skip
def patch_meeting(body: MeetingPatch, meeting: OwnedMeeting, db: SessionDep) -> Meeting:
    title = body.title.strip()
    if not title:
        raise ApiError("invalid_title", "Der Titel darf nicht leer sein.", 422)
    meeting.title = title
    db.add(meeting)
    db.commit()
    db.refresh(meeting)
    return meeting


@router.delete(
    "/{meeting_id}",
    summary="Delete a meeting",
    description="Removes the meeting with all rows (segments, summaries, jobs, ...) and files.",
    status_code=204,
    responses=error_responses(401, 404),
)
def delete_meeting(meeting: OwnedMeeting, db: SessionDep) -> None:
    meeting_id = meeting.id
    db.delete(meeting)  # child rows go via ON DELETE CASCADE
    db.commit()
    live.close(meeting_id)
    storage.delete_meeting_files(meeting_id)


# --- chunk protocol -----------------------------------------------------------------------


@router.get(
    "/{meeting_id}/parts/{part}",
    summary="Upload state of a part",
    description="`next_seq` tells a client where to resume. The next, not yet started part "
    "(highest index + 1) reports `next_seq` 0.",
    response_model=PartOut,
    responses=error_responses(401, 404),
)
def get_part(meeting: OwnedMeeting, part: PartIdx, db: SessionDep) -> PartOut:
    parts = _parts(db, meeting.id)
    if part < len(parts):
        return _part_out(parts[part])
    if part == len(parts) and meeting.status in OPEN_STATUSES:
        return PartOut(part=part, mime=parts[-1].mime, next_seq=0, bytes=0, closed=False)
    raise ApiError("part_not_found", "Teil nicht gefunden.", 404)


@router.put(
    "/{meeting_id}/parts/{part}/chunks/{seq}",
    summary="Append a chunk (body = raw bytes)",
    description="`seq == next_seq`: appended, 200. `seq < next_seq`: already stored, 200 and "
    "nothing changes. `seq > next_seq`: 409 `chunk_out_of_order` with `detail.next_seq`; resend "
    "from there. Starting a new part (index = highest + 1, `seq` 0) closes the previous one. "
    "A whole file may be sent as the single chunk `seq=0`.",
    response_model=ChunkAck,
    responses=error_responses(401, 404, 409, 413, 422),
)
async def put_chunk(
    meeting: OwnedMeeting, part: PartIdx, seq: Seq, request: Request, db: SessionDep
) -> ChunkAck:
    # Short sync DB calls run inline: this route is async to stream the body to disk.
    async with _part_lock(meeting.id, part):
        db.refresh(meeting)
        if meeting.status not in OPEN_STATUSES:
            raise ApiError("meeting_not_open", "Das Meeting ist bereits abgeschlossen.", 409)
        parts = _parts(db, meeting.id)
        row = parts[part] if part < len(parts) else None
        if row is None and part != len(parts):
            raise ApiError("part_not_found", "Teil nicht gefunden.", 404)
        next_seq = row.next_seq if row else 0
        if seq < next_seq:
            return ChunkAck(next_seq=next_seq)
        if seq > next_seq:
            raise ApiError(
                "chunk_out_of_order",
                "Chunk außerhalb der Reihenfolge, bitte ab next_seq erneut senden.",
                409,
                {"next_seq": next_seq},
            )
        if row is not None and row.closed:
            raise ApiError("part_closed", "Dieser Teil ist bereits geschlossen.", 409)
        if row is None:  # a new part closes the previous one
            for p in parts:
                p.closed = True
                db.add(p)
            row = AudioPart(meeting_id=meeting.id, idx=part, mime=parts[-1].mime)
        try:
            size = await storage.append_stream(
                meeting.id, part, request.stream(), storage.ext_for_mime(row.mime), row.bytes
            )
        except storage.UploadTooLargeError as exc:
            db.rollback()
            raise ApiError(
                "upload_too_large", "Die Datei überschreitet die maximale Größe.", 413
            ) from exc
        if size == row.bytes:
            db.rollback()
            raise ApiError("empty_chunk", "Der Chunk ist leer.", 422)
        start_size = row.bytes
        row.next_seq += 1
        row.bytes = size
        db.add(row)
        db.commit()
        if meeting.source == MeetingSource.live:
            await _forward_to_preview(meeting.id, row, seq, start_size)
        return ChunkAck(next_seq=row.next_seq)


def _read_slice(path, start: int, end: int) -> bytes:  # noqa: ANN001
    with path.open("rb") as f:
        f.seek(start)
        return f.read(end - start)


async def _forward_to_preview(meeting_id: str, row: AudioPart, seq: int, start: int) -> None:
    """Best effort: nothing in here may fail the upload (see app/live.py)."""
    try:
        end = min(row.bytes, start + live.MAX_CHUNK_BYTES + 1)
        data = await asyncio.to_thread(_read_slice, _part_file(meeting_id, row), start, end)
        live.feed(meeting_id, row.idx, seq, data)
    except Exception as exc:
        logger.exception("Cannot forward chunk to the live preview of meeting %s", meeting_id)
        live.mark_degraded(meeting_id, exc)


# --- finish & audio -----------------------------------------------------------------------


@router.post(
    "/{meeting_id}/finish",
    summary="Finish recording/upload and start the pipeline",
    description="Closes all parts, determines `duration_s` and queues transcription. "
    "Idempotent: calling it again on a finished meeting returns it unchanged.",
    response_model=MeetingOut,
    responses=error_responses(401, 404, 422, 503),
)
async def finish_meeting(meeting: OwnedMeeting, db: SessionDep) -> Meeting:
    if meeting.status not in OPEN_STATUSES:
        return meeting
    parts = [p for p in _parts(db, meeting.id) if p.bytes > 0]
    if not parts:
        raise ApiError("no_audio", "Es wurde noch kein Audio hochgeladen.", 422)
    durations: list[float | None] = []
    try:
        for p in parts:
            durations.append(await media.probe_duration(_part_file(meeting.id, p)))
    except media.MediaToolMissingError as exc:
        raise ApiError("media_tool_missing", "Audioverarbeitung ist nicht verfügbar.", 503) from exc
    except media.MediaError as exc:
        raise ApiError("audio_unreadable", "Die Audiodatei ist nicht lesbar.", 422) from exc
    db.refresh(meeting)  # a concurrent finish may have won while we were probing
    if meeting.status not in OPEN_STATUSES:
        return meeting
    for p in _parts(db, meeting.id):
        p.closed = True
        db.add(p)
    known = [d for d in durations if d is not None]
    meeting.duration_s = sum(known) if len(known) == len(durations) else None
    meeting.status = MeetingStatus.queued
    meeting.status_detail = "In der Warteschlange"
    meeting.finished_at = utcnow()
    db.add(meeting)
    db.add(Job(meeting_id=meeting.id, kind=JobKind.transcribe))
    db.commit()
    db.refresh(meeting)
    live.close(meeting.id)
    return meeting


@router.get(
    "/{meeting_id}/transcript",
    summary="Transcript segments",
    description="All segments in time order; empty until transcription has finished.",
    response_model=list[SegmentOut],
    responses=error_responses(401, 404),
)
def get_transcript(meeting: ReadableMeeting, db: SessionDep) -> list[Segment]:
    return list(
        db.exec(select(Segment).where(Segment.meeting_id == meeting.id).order_by(col(Segment.idx)))
    )


@router.get(
    "/{meeting_id}/audio",
    summary="Audio stream (HTTP Range supported)",
    description="Several parts are joined on demand into one M4A file and cached.",
    response_class=FileResponse,
    responses=error_responses(401, 404, 409, 410, 422, 503),
)
async def get_audio(meeting: ReadableMeeting, db: SessionDep) -> FileResponse:
    if meeting.audio_deleted_at is not None:
        raise ApiError("audio_deleted", "Das Audio wurde gelöscht.", 410)
    if meeting.status in OPEN_STATUSES:
        raise ApiError("audio_not_ready", "Das Meeting ist noch nicht abgeschlossen.", 409)
    parts = [p for p in _parts(db, meeting.id) if p.bytes > 0]
    paths = [_part_file(meeting.id, p) for p in parts]
    if not paths or not all(p.is_file() for p in paths):
        raise ApiError("audio_not_found", "Keine Audiodatei vorhanden.", 404)
    mime = parts[0].mime.split(";")[0]
    if len(paths) == 1 and mime in PLAYABLE_EVERYWHERE:
        return FileResponse(paths[0], media_type=mime)
    merged = storage.merged_path(meeting.id)
    if not merged.is_file():
        try:
            await media.merge_parts(paths, merged)
        except media.MediaToolMissingError as exc:
            raise ApiError(
                "media_tool_missing", "Audioverarbeitung ist nicht verfügbar.", 503
            ) from exc
        except media.MediaError as exc:
            raise ApiError("audio_unreadable", "Die Audiodatei ist nicht lesbar.", 422) from exc
    return FileResponse(merged, media_type="audio/mp4")


# --- retry & events -----------------------------------------------------------------------


@router.post(
    "/{meeting_id}/retry",
    summary="Retry a failed meeting",
    description="Re-queues the failed job (attempts reset). Only valid when `status` is `failed`.",
    response_model=MeetingOut,
    responses=error_responses(401, 404, 409, 410),
)
async def retry_meeting(meeting: OwnedMeeting, db: SessionDep) -> Meeting:
    not_failed = ApiError(
        "not_failed", "Nur fehlgeschlagene Meetings können wiederholt werden.", 409
    )
    if meeting.status != MeetingStatus.failed:
        raise not_failed
    if meeting.audio_deleted_at is not None:
        raise ApiError("audio_deleted", "Das Audio wurde gelöscht.", 410)
    # compare-and-set: of two concurrent retries only one wins (no duplicate jobs)
    won = db.execute(
        update(Meeting)
        .where(Meeting.id == meeting.id, Meeting.status == MeetingStatus.failed)  # type: ignore[arg-type]
        .values(status=MeetingStatus.queued)
    )
    if won.rowcount != 1:  # type: ignore[attr-defined]
        db.rollback()
        raise not_failed
    job = db.exec(
        select(Job)
        .where(Job.meeting_id == meeting.id, Job.status == JobStatus.failed)
        .order_by(col(Job.id).desc())
    ).first()
    if job is None:  # failed without a failed job row: start over from the beginning
        db.add(Job(meeting_id=meeting.id, kind=JobKind.transcribe))
    else:
        job.status, job.attempts, job.error, job.run_after = JobStatus.queued, 0, None, utcnow()
        db.add(job)
    meeting.status = MeetingStatus.queued
    meeting.status_detail = "In der Warteschlange"
    meeting.progress, meeting.error = 0.0, None
    db.add(meeting)
    db.commit()
    db.refresh(meeting)
    broadcaster.publish(meeting.id, "status", status_payload(meeting))
    return meeting


def status_payload(m: Meeting) -> dict:
    return {
        "status": m.status,
        "progress": m.progress,
        "status_detail": m.status_detail,
        "error": m.error,
    }


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


def _read_status(meeting_id: str) -> dict | None:
    with Session(get_engine()) as db:  # own short session: streams must not pin a connection
        meeting = db.get(Meeting, meeting_id)
        return status_payload(meeting) if meeting else None


def _read_live(meeting_id: str) -> dict | None:
    with Session(get_engine()) as db:
        meeting = db.get(Meeting, meeting_id)
        return meeting.live_snapshot if meeting else None


def _can_read(meeting_id: str, user_id: int) -> bool:
    """Access check for a running stream: a revoked share or a deleted meeting ends it."""
    with Session(get_engine()) as db:
        meeting = db.get(Meeting, meeting_id)
        if meeting is None:
            return False
        return meeting.owner_id == user_id or is_shared_with(db, meeting_id, user_id)


async def event_stream(meeting_id: str, user_id: int) -> AsyncIterator[str]:
    """Snapshot `status` event, then every broadcast event; a comment line keeps proxies awake.

    Access is re-checked on every heartbeat: a revoked viewer stops receiving within
    SSE_HEARTBEAT_S.
    """
    with broadcaster.subscribe(meeting_id) as queue:  # subscribe first: no event can fall in a gap
        initial = await asyncio.to_thread(_read_status, meeting_id)
        if initial is None:
            return
        yield _sse("status", initial)
        snapshot = await asyncio.to_thread(_read_live, meeting_id)
        if snapshot:  # a reconnecting client sees the text so far
            yield _sse("live", snapshot)
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), SSE_HEARTBEAT_S)
            except TimeoutError:
                if not await asyncio.to_thread(_can_read, meeting_id, user_id):
                    return
                yield ": ping\n\n"
                continue
            yield _sse(event["event"], event["data"])


@router.get(
    "/{meeting_id}/events",
    summary="Server-sent events: status, progress, live transcript",
    description="`text/event-stream`. Events: `status` (`status`, `progress`, `status_detail`, "
    "`error`; sent first as snapshot, then on every change), `live` (live preview of a `live` "
    "meeting: `state` `ok`|`degraded`, `segments` [`part`, `start_s`, `end_s`, `speaker`, `text`], "
    "`buffer` = not yet confirmed text; the last stored one is replayed after `status`). "
    "Works with cookie and bearer token (use fetch streaming for the latter).",
    response_class=StreamingResponse,
    responses=error_responses(401, 404),
)
async def meeting_events(
    meeting: ReadableMeeting, user: CurrentUser, db: SessionDep
) -> StreamingResponse:
    meeting_id, user_id = meeting.id, user.id
    db.close()  # the stream runs for hours: do not pin a pooled DB connection
    return StreamingResponse(
        event_stream(meeting_id, user_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
