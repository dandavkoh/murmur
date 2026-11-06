"""Live transcript preview (docs/architecture.md §5 point 2) and the stale-recording sweep.

Chunks of a `live` meeting are also forwarded to a murmur-asr `WS /v1/live` session (one session
per audio part: a part is one continuous WebM stream with its header in chunk 0). Results go out
as SSE `live` events; a snapshot is stored in `meeting.live_snapshot` at most
every SNAPSHOT_INTERVAL_S.

The preview is best effort and must NEVER disturb the ingest: `feed()` is synchronous, does no I/O
and swallows every error; the ASR session runs in its own task. If it fails, the preview is
`degraded` (logged and reported as a `live` event), the uploaded audio and the final transcript
(re-transcribed from the stored file) are unaffected.

ponytail: lines of an earlier part are kept as sent, but speaker labels and timestamps restart per
part (one ASR session each); a part that does not start with seq 0 (e.g. after a server restart)
has no preview; when a new part starts, the flush of the previous part is dropped; a session that
failed or idled out stays dead for the rest of its part (a WebM stream cannot restart without its
header); REUSE_LIVE_TRANSCRIPT (§5 point 3) is not implemented.
"""

import asyncio
import contextlib
import json
import logging
import time
from collections import deque
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Any

import websockets
from sqlmodel import Session, col, select

from app import asr, storage
from app.config import get_settings
from app.db import get_engine
from app.events import broadcaster
from app.models import Meeting, MeetingSource, MeetingStatus, utcnow

logger = logging.getLogger(__name__)

SNAPSHOT_INTERVAL_S = 5.0
QUEUE_CHUNKS = 200  # backlog towards murmur-asr; a full queue marks the preview degraded
MAX_CHUNK_BYTES = 1024 * 1024  # live chunks are seconds of audio; bigger ones are not forwarded
CONNECT_TIMEOUT_S = 10
SEND_TIMEOUT_S = 30
IDLE_TIMEOUT_S = 120  # no chunk for this long: release the ASR session (this part has no preview)
CLOSE_TIMEOUT_S = 5  # how long a closing session may wait for the service's final update
STALE_SWEEP_INTERVAL_S = 600
NO_AUDIO_MESSAGE = "Die Aufnahme enthielt kein Audio."
UNREADABLE_AUDIO_MESSAGE = "Die Aufnahme ist nicht lesbar."
# ponytail: any ffprobe failure counts as unreadable (a transient one, e.g. OOM, fails the meeting
# too, and one bad part fails all); upgrade path: bounded retries or skipping the bad part.
# finish errors that can never heal by waiting: the meeting is failed instead of retried every sweep
PERMANENT_FINISH_ERRORS = {
    "no_audio": NO_AUDIO_MESSAGE,
    "audio_unreadable": UNREADABLE_AUDIO_MESSAGE,
}


class _Live:
    """The preview of one live meeting; follows the current audio part."""

    def __init__(self, meeting_id: str, part: int, prior: list[dict[str, Any]], start: bool):
        self.meeting_id = meeting_id
        self.part = part
        self.prior = prior  # segments of earlier parts
        self.segments = prior
        self.buffer = ""
        self.failed = not start
        self.closing = False
        self.dirty = False
        self._last_snapshot = float("-inf")
        self._last_payload: dict[str, Any] | None = None
        self.queue: asyncio.Queue[bytes | None] = asyncio.Queue(QUEUE_CHUNKS)
        self.task = asyncio.create_task(self._run()) if start else None
        if self.task:  # asyncio holds tasks weakly; a closed session's flush must live on
            _tasks.add(self.task)
            self.task.add_done_callback(_tasks.discard)
        if not start:
            self._publish()  # tell the client right away: no preview for this part

    # -- called from the ingest route (never blocks) --

    def put(self, data: bytes) -> None:
        if self.failed or self.closing:
            return
        try:
            self.queue.put_nowait(data)
        except asyncio.QueueFull:
            self._fail("preview queue full")

    def close(self) -> None:
        """Flush and end the session in the background."""
        self.closing = True
        try:
            self.queue.put_nowait(None)
        except asyncio.QueueFull:
            self._end_now()

    def _end_now(self) -> None:
        """Drop the backlog and end the sending side (the session closes gracefully)."""
        while not self.queue.empty():
            self.queue.get_nowait()
        self.queue.put_nowait(None)

    # -- state + events --

    def _payload(self) -> dict[str, Any]:
        return {
            "state": "degraded" if self.failed else "ok",
            "segments": self.segments,
            "buffer": self.buffer,
        }

    def _publish(self) -> None:
        payload = self._payload()
        if payload == self._last_payload:
            return
        self._last_payload = payload
        self.dirty = True
        broadcaster.publish(self.meeting_id, "live", payload)

    def _fail(self, reason: object) -> None:
        if self.failed:
            return
        self.failed = True
        if not self.closing:
            logger.warning("Live preview of meeting %s degraded: %s", self.meeting_id, reason)
            self.buffer = ""
            self._publish()
        self._end_now()

    async def _save_snapshot(self) -> None:
        self.dirty = False
        self._last_snapshot = time.monotonic()
        try:
            await asyncio.to_thread(_write_snapshot, self.meeting_id, self._payload())
        except Exception:
            logger.exception("Cannot store live snapshot of meeting %s", self.meeting_id)

    # -- ASR session --

    async def _run(self) -> None:
        settings = get_settings()
        try:
            async with websockets.connect(
                asr.live_url(settings.asr_base_url, settings.asr_language),
                additional_headers=asr.auth_headers(),
                max_size=None,
                ping_interval=None,
                open_timeout=CONNECT_TIMEOUT_S,
            ) as ws:
                send = asyncio.create_task(self._send(ws))
                receive = asyncio.create_task(self._receive(ws))
                try:
                    await asyncio.wait({send, receive}, return_when=asyncio.FIRST_COMPLETED)
                    if receive.done():
                        receive.result()  # the service ended or failed while we sent
                    else:
                        send.result()
                        with contextlib.suppress(
                            TimeoutError
                        ):  # the service may not answer the flush
                            await asyncio.wait_for(receive, CLOSE_TIMEOUT_S)
                finally:
                    for task in (send, receive):
                        task.cancel()
                    await asyncio.gather(send, receive, return_exceptions=True)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # incl. TimeoutError (connect/send), OSError, AsrError
            self._fail(exc)
        finally:
            if self.dirty:  # also when closing: the last state is what a reconnecting client gets
                with contextlib.suppress(Exception):
                    await asyncio.shield(self._save_snapshot())

    async def _send(self, ws: websockets.ClientConnection) -> None:
        while True:
            try:
                chunk = await asyncio.wait_for(self.queue.get(), IDLE_TIMEOUT_S)
            except TimeoutError:
                self._fail(f"no chunk for {IDLE_TIMEOUT_S} s")
                break
            if chunk is None:
                break
            await asyncio.wait_for(ws.send(chunk), SEND_TIMEOUT_S)
        await ws.send(b"")  # end of audio

    async def _receive(self, ws: websockets.ClientConnection) -> None:
        async for raw in ws:
            msg = json.loads(raw)
            if msg.get("type") == "done":
                return
            if msg.get("type") == "error":
                raise asr.AsrError(f"murmur-asr error: {msg.get('message')}")
            if msg.get("type") == "update" and not (self.closing or self.failed):
                await self._update(msg)
        if not self.closing:
            raise asr.AsrError("murmur-asr closed the preview session")

    async def _update(self, msg: dict[str, Any]) -> None:
        segments = asr.normalize(msg["segments"])
        self.segments = self.prior + [{"part": self.part, **asdict(s)} for s in segments]
        self.buffer = (msg.get("buffer") or "").strip()
        self._publish()
        if self.dirty and time.monotonic() - self._last_snapshot >= SNAPSHOT_INTERVAL_S:
            await self._save_snapshot()


def _write_snapshot(meeting_id: str, payload: dict[str, Any]) -> None:
    with Session(get_engine()) as db:
        meeting = db.get(Meeting, meeting_id)
        if meeting is not None:
            meeting.live_snapshot = payload
            db.add(meeting)
            db.commit()


_sessions: dict[str, _Live] = {}
_tasks: set[asyncio.Task] = set()
# Meetings closed recently: a chunk racing with finish/delete must not open a new session.
_closed: deque[str] = deque(maxlen=1000)


def feed(meeting_id: str, part: int, seq: int, data: bytes) -> None:
    """Hand a stored chunk to the preview. Never raises, never blocks."""
    try:
        if meeting_id in _closed:
            return
        live = _sessions.get(meeting_id)
        if live is None or live.part != part:
            prior = live.segments if live else []
            if live:
                live.close()
            live = _sessions[meeting_id] = _Live(meeting_id, part, prior, start=seq == 0)
        if len(data) > MAX_CHUNK_BYTES:
            live._fail("chunk too large for the preview")
        live.put(data)
    except Exception:
        logger.exception("Live preview feed failed for meeting %s", meeting_id)


def close(meeting_id: str) -> None:
    """The meeting is finished (or deleted): end its preview session."""
    _closed.append(meeting_id)
    live = _sessions.pop(meeting_id, None)
    if live is not None:
        live.close()


def mark_degraded(meeting_id: str, reason: object) -> None:
    """A chunk could not be forwarded: the WebM stream has a hole, the preview would be garbage."""
    live = _sessions.get(meeting_id)
    if live is not None:
        live._fail(reason)


# --- stale recordings (architecture.md §10) --------------------------------------------------


def _last_activity(meeting: Meeting) -> datetime:
    """Newest audio file write, else creation (chunks have no timestamp in the DB)."""
    d = storage.audio_dir(meeting.id)
    mtimes = [f.stat().st_mtime for f in d.iterdir() if f.is_file()] if d.is_dir() else []
    return datetime.fromtimestamp(max(mtimes), UTC) if mtimes else meeting.created_at


def _stale_meetings() -> list[str]:
    limit = utcnow() - timedelta(hours=get_settings().stale_recording_hours)
    with Session(get_engine()) as db:
        rows = db.exec(
            select(Meeting).where(
                Meeting.status == MeetingStatus.recording,
                Meeting.source == MeetingSource.live,
                col(Meeting.created_at) < limit,
            )
        ).all()
        return [m.id for m in rows if _last_activity(m) < limit]


async def sweep_stale() -> int:
    """Finish `recording` meetings without a chunk for STALE_RECORDING_HOURS; returns the count."""
    from app.errors import ApiError  # noqa: PLC0415  (routes import this module: avoid a cycle)
    from app.routes.meetings import finish_meeting  # noqa: PLC0415

    done = 0
    for meeting_id in await asyncio.to_thread(_stale_meetings):
        try:
            with Session(get_engine()) as db:
                meeting = db.get(Meeting, meeting_id)
                if meeting is None or meeting.status != MeetingStatus.recording:
                    continue
                try:
                    await finish_meeting(meeting, db)
                except ApiError as exc:
                    if exc.code not in PERMANENT_FINISH_ERRORS:
                        raise  # e.g. ffprobe missing: transient, the next sweep tries again
                    db.refresh(meeting)
                    if meeting.status != MeetingStatus.recording:
                        continue  # the user finished it while we were probing
                    meeting.status = MeetingStatus.failed
                    meeting.error = PERMANENT_FINISH_ERRORS[exc.code]
                    db.add(meeting)
                    db.commit()
                    broadcaster.publish(meeting_id, "status", {
                        "status": meeting.status, "progress": meeting.progress,
                        "status_detail": meeting.status_detail, "error": meeting.error,
                    })  # fmt: skip
            close(meeting_id)
            done += 1
            logger.info("Finished stale recording %s", meeting_id)
        except Exception:
            logger.exception("Cannot finish stale recording %s", meeting_id)
    return done


async def _sweep_loop() -> None:
    while True:
        await asyncio.sleep(STALE_SWEEP_INTERVAL_S)
        try:
            await sweep_stale()
        except Exception:
            logger.exception("Stale-recording sweep failed")


@contextlib.asynccontextmanager
async def running_live():  # noqa: ANN201
    """Lifespan helper: the stale sweep; on exit all preview sessions are stopped."""
    sweeper = asyncio.create_task(_sweep_loop())
    try:
        yield
    finally:
        sweeper.cancel()
        tasks = list(_tasks)
        for task in tasks:
            task.cancel()
        _sessions.clear()
        await asyncio.gather(sweeper, *tasks, return_exceptions=True)
