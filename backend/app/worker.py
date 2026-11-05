"""DB-backed job queue and its worker loop (docs/architecture.md §7).

Restart-safe: a job found `running` at startup was interrupted by a crash/kill and goes back to
`queued` (counting as one attempt); handlers must therefore be idempotent and start from scratch.
"""

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, update
from sqlmodel import Session, col, select

from app import mail, speakers, storage, summarize, wlk
from app.config import get_settings
from app.db import get_engine
from app.events import broadcaster
from app.models import (
    AudioPart,
    Job,
    JobKind,
    JobStatus,
    Meeting,
    MeetingStatus,
    Segment,
    Speaker,
    User,
    utcnow,
)

logger = logging.getLogger(__name__)

POLL_INTERVAL_S = 2.0
BACKOFF_BASE_S = 30  # run_after = now + BACKOFF_BASE_S * 2**attempts
PROGRESS_EVENT_INTERVAL_S = 0.5
ERROR_MAX_LEN = 500
FAILED_MESSAGE = "Die Verarbeitung ist fehlgeschlagen. Bitte versuche es erneut."
SUMMARY_FAILED_MESSAGE = "Das Protokoll konnte nicht erstellt werden. Bitte versuche es erneut."
NO_SPEECH_MESSAGE = "Im Audio wurde keine Sprache erkannt."
# WLK sometimes answers a valid session with an empty or cut-off transcript (seen in the backend05
# spike; the same file works on the next call), so such a result is re-requested right away.
SUSPECT_RERUNS = 2
SUSPECT_MIN_DURATION_S = 120  # coverage is only judged on audio at least this long
SUSPECT_MIN_COVERAGE = 0.5  # segments must span this fraction of the audio length
# WLK's decoder can stop emitting text while diarization goes on: one segment then spans hours
# with a single sentence (integration03; speech is ~12 chars/s). Silence is not affected, WLK
# reports it as separate pause lines.
STALL_SEGMENT_S = 120
STALL_MAX_CHARS_PER_S = 1.0


class JobError(Exception):
    """Failure with a German text for the user, shown once the job has used up its attempts."""

    def __init__(self, user_message: str, detail: str = "") -> None:
        super().__init__(detail or user_message)
        self.user_message = user_message


@dataclass(frozen=True)
class JobInfo:
    id: int
    meeting_id: str
    kind: JobKind
    attempts: int


Handler = Callable[[JobInfo], Awaitable[None]]
HANDLERS: dict[JobKind, Handler] = {}


def handler(kind: JobKind) -> Callable[[Handler], Handler]:
    def register(fn: Handler) -> Handler:
        HANDLERS[kind] = fn
        return fn

    return register


# --- meeting status + events ----------------------------------------------------------------


def _write_meeting(meeting_id: str, fields: dict[str, Any]) -> dict[str, Any] | None:
    with Session(get_engine()) as db:
        meeting = db.get(Meeting, meeting_id)
        if meeting is None:  # deleted while the job was running
            return None
        for key, value in fields.items():
            setattr(meeting, key, value)
        db.add(meeting)
        db.commit()
        return {
            "status": meeting.status,
            "progress": meeting.progress,
            "status_detail": meeting.status_detail,
            "error": meeting.error,
        }


async def set_meeting(meeting_id: str, **fields: Any) -> None:
    """Persist meeting fields and broadcast the new state as SSE `status` event."""
    payload = await asyncio.to_thread(_write_meeting, meeting_id, fields)
    if payload is not None:
        broadcaster.publish(meeting_id, "status", payload)


class ProgressReporter:
    """Throttled `progress` + `status_detail` updates for a running job."""

    def __init__(self, meeting_id: str) -> None:
        self._meeting_id = meeting_id
        self._last = 0.0

    async def __call__(self, progress: float, detail: str) -> None:
        now = time.monotonic()
        if now - self._last < PROGRESS_EVENT_INTERVAL_S:
            return
        self._last = now
        await set_meeting(
            self._meeting_id, progress=min(max(progress, 0.0), 1.0), status_detail=detail
        )


# --- queue operations (sync, own short transactions) ---------------------------------------


def enqueue(db: Session, meeting_id: str, kind: JobKind) -> Job:
    job = Job(meeting_id=meeting_id, kind=kind)
    db.add(job)
    return job


def claim() -> JobInfo | None:
    """Atomically move the oldest due `queued` job to `running` (UPDATE ... RETURNING)."""
    now = utcnow()
    oldest_due = (
        select(Job.id)
        .where(Job.status == JobStatus.queued, Job.run_after <= now)
        .order_by(Job.run_after, Job.id)  # type: ignore[arg-type]
        .limit(1)
        .scalar_subquery()
    )
    stmt = (
        update(Job)
        .where(Job.id == oldest_due, Job.status == JobStatus.queued)  # type: ignore[arg-type]
        .values(status=JobStatus.running, started_at=now)
        .returning(Job.id, Job.meeting_id, Job.kind, Job.attempts)
    )
    with Session(get_engine()) as db:
        row = db.execute(stmt).first()
        db.commit()
    return JobInfo(*row) if row else None


def _register_failure(
    db: Session, job: Job, error: str, user_message: str = FAILED_MESSAGE
) -> dict[str, Any]:
    """Count one failed/interrupted attempt: requeue with backoff or give up. Caller commits.

    Returns the meeting fields to write.
    """
    job.attempts += 1
    job.error = error[:ERROR_MAX_LEN]
    if job.attempts >= get_settings().job_max_attempts:
        job.status = JobStatus.failed
        job.finished_at = utcnow()
        return {"status": MeetingStatus.failed, "error": user_message, "status_detail": None}
    delay = BACKOFF_BASE_S * 2**job.attempts
    job.status = JobStatus.queued
    job.run_after = utcnow() + timedelta(seconds=delay)
    return {
        "status": MeetingStatus.queued,
        "progress": 0.0,
        "status_detail": f"Neuer Versuch in {delay} s",
    }


def _fail(
    job_id: int, error: str, user_message: str = FAILED_MESSAGE
) -> tuple[str, dict[str, Any]] | None:
    with Session(get_engine()) as db:
        job = db.get(Job, job_id)
        if job is None:  # the meeting (and its jobs) was deleted while the job ran
            return None
        fields = _register_failure(db, job, error, user_message)
        db.add(job)
        db.commit()
        if job.kind == JobKind.email:  # a mail problem never changes the finished meeting
            return None
        return job.meeting_id, fields


def _complete(job_id: int) -> None:
    with Session(get_engine()) as db:
        job = db.get(Job, job_id)
        if job is not None:
            job.status = JobStatus.done
            job.finished_at = utcnow()
            db.add(job)
            db.commit()


def _requeue_without_penalty(job_id: int) -> None:
    """Graceful shutdown: the job did not fail, it just did not finish."""
    with Session(get_engine()) as db:
        job = db.get(Job, job_id)
        if job is not None and job.status == JobStatus.running:
            job.status = JobStatus.queued
            db.add(job)
            meeting = None if job.kind == JobKind.email else db.get(Meeting, job.meeting_id)
            if meeting is not None:
                meeting.status = MeetingStatus.queued
                meeting.status_detail = "In der Warteschlange"
                meeting.progress = 0.0
                db.add(meeting)
            db.commit()


def recover_interrupted() -> int:
    """At startup: `running` jobs belong to a dead process. Requeue them (attempts += 1)."""
    with Session(get_engine()) as db:
        jobs = db.exec(select(Job).where(Job.status == JobStatus.running)).all()
        for job in jobs:
            fields = _register_failure(db, job, "interrupted by restart")
            job.run_after = utcnow()  # a crash is not the job's fault: no backoff
            if fields["status"] == MeetingStatus.queued:
                fields["status_detail"] = "In der Warteschlange"
            meeting = None if job.kind == JobKind.email else db.get(Meeting, job.meeting_id)
            if meeting is not None:
                for key, value in fields.items():
                    setattr(meeting, key, value)
                db.add(meeting)
            db.add(job)
            logger.warning("Job %s (%s) was interrupted: now %s", job.id, job.kind, job.status)
        db.commit()
        return len(jobs)


# --- the loop -------------------------------------------------------------------------------


async def run_job(job: JobInfo) -> None:
    fn = HANDLERS.get(job.kind)
    try:
        if fn is None:
            raise RuntimeError(f"no handler for job kind {job.kind}")
        await fn(job)
    except asyncio.CancelledError:
        await asyncio.shield(asyncio.to_thread(_requeue_without_penalty, job.id))
        raise
    except Exception as exc:
        logger.exception("Job %s (%s) failed", job.id, job.kind)
        failure = await asyncio.to_thread(
            _fail, job.id, f"{type(exc).__name__}: {exc}",
            getattr(exc, "user_message", FAILED_MESSAGE),
        )  # fmt: skip
        if failure is not None:
            await set_meeting(failure[0], **failure[1])
    else:
        await asyncio.to_thread(_complete, job.id)


async def _loop() -> None:
    while True:
        try:
            job = await asyncio.to_thread(claim)
            if job is not None:
                await run_job(job)
                continue
        except Exception:  # e.g. "database is locked": the loop must survive
            logger.exception("Worker loop error")
        await asyncio.sleep(POLL_INTERVAL_S)


@contextlib.asynccontextmanager
async def running_workers():  # noqa: ANN201
    """Lifespan helper: recover interrupted jobs, run `WORKER_CONCURRENCY` loops, stop on exit."""
    settings = get_settings()
    if not settings.worker_enabled:
        yield
        return
    recovered = await asyncio.to_thread(recover_interrupted)
    if recovered:
        logger.warning("Recovered %d interrupted job(s)", recovered)
    tasks = [asyncio.create_task(_loop()) for _ in range(max(1, settings.worker_concurrency))]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


# --- handlers --------------------------------------------------------------------------------


_clock = summarize.clock


def _audio_files(meeting_id: str) -> list:
    with Session(get_engine()) as db:
        parts = db.exec(
            select(AudioPart)
            .where(AudioPart.meeting_id == meeting_id, AudioPart.bytes > 0)
            .order_by(col(AudioPart.idx))
        ).all()
        return [storage.part_path(meeting_id, p.idx, storage.ext_for_mime(p.mime)) for p in parts]


def _save_transcript(meeting_id: str, result: wlk.Transcript) -> None:
    """Replace segments and speakers in one transaction (idempotent for restarts/retries)."""
    with Session(get_engine()) as db:
        db.execute(delete(Segment).where(Segment.meeting_id == meeting_id))  # type: ignore[arg-type]
        db.execute(delete(Speaker).where(Speaker.meeting_id == meeting_id))  # type: ignore[arg-type]
        db.execute(  # a crash after this commit reruns transcribe: no duplicate follow-up job
            delete(Job).where(
                Job.meeting_id == meeting_id,  # type: ignore[arg-type]
                Job.kind.in_((JobKind.speakers, JobKind.summarize)),  # type: ignore[attr-defined]
                Job.status.in_((JobStatus.queued, JobStatus.running)),  # type: ignore[attr-defined]
            )
        )
        for idx, seg in enumerate(result.segments):
            db.add(
                Segment(
                    meeting_id=meeting_id,
                    idx=idx,
                    start_s=seg.start_s,
                    end_s=seg.end_s,
                    speaker=seg.speaker,
                    text=seg.text,
                )  # fmt: skip
            )
        for label in sorted({s.speaker for s in result.segments}):
            db.add(Speaker(meeting_id=meeting_id, label=label))
        meeting = db.get(Meeting, meeting_id)
        if meeting is not None:
            meeting.duration_s = result.duration_s
            meeting.language = result.language or meeting.language
            db.add(meeting)
        db.add(Job(meeting_id=meeting_id, kind=JobKind.speakers))
        db.commit()


def _stalled(seg: wlk.Segment) -> bool:
    length = seg.end_s - seg.start_s
    return length >= STALL_SEGMENT_S and len(seg.text) / length < STALL_MAX_CHARS_PER_S


def _suspicious(result: wlk.Transcript) -> bool:
    """Empty, mostly uncovered, or holding a segment where WLK stopped producing text."""
    if not result.segments:
        return True
    if any(_stalled(seg) for seg in result.segments):
        return True
    spoken = sum(seg.end_s - seg.start_s for seg in result.segments)
    covered = spoken / result.duration_s if result.duration_s else 1.0
    return result.duration_s >= SUSPECT_MIN_DURATION_S and covered < SUSPECT_MIN_COVERAGE


async def _transcribe_checked(files: list, on_progress: wlk.OnProgress, meeting_id: str):  # noqa: ANN202
    """Transcribe; re-request an empty/cut-off result, accept a partial one after the last rerun."""
    for run in range(SUSPECT_RERUNS + 1):
        result = await wlk.transcribe(files, on_progress)
        if not _suspicious(result):
            return result
        logger.warning(
            "Meeting %s: suspicious transcript (%d segments for %.0f s), run %d of %d",
            meeting_id, len(result.segments), result.duration_s, run + 1, SUSPECT_RERUNS + 1,
        )  # fmt: skip
    if not result.segments:
        raise JobError(NO_SPEECH_MESSAGE, "WLK returned no speech")
    return result  # partial but non-empty: better than failing a meeting that has text


@handler(JobKind.transcribe)
async def transcribe_job(job: JobInfo) -> None:
    files = await asyncio.to_thread(_audio_files, job.meeting_id)
    if not files:
        raise RuntimeError("no audio files")
    await set_meeting(
        job.meeting_id,
        status=MeetingStatus.transcribing,
        progress=0.0,
        status_detail="Transkribiere 00:00:00",
        error=None,
    )
    report = ProgressReporter(job.meeting_id)

    async def on_progress(done_s: float, fed_s: float) -> None:
        # the total is the audio fed so far; it only becomes final when the feed ends
        await report(
            done_s / fed_s if fed_s else 0.0, f"Transkribiere {_clock(done_s)} / {_clock(fed_s)}"
        )

    result = await _transcribe_checked(files, on_progress, job.meeting_id)
    await asyncio.to_thread(_save_transcript, job.meeting_id, result)
    await set_meeting(
        job.meeting_id,
        status=MeetingStatus.summarizing,
        progress=0.0,
        status_detail="Analysiere Sprecher",
    )


@handler(JobKind.speakers)
async def speakers_job(job: JobInfo) -> None:
    try:
        await speakers.suggest(job.meeting_id)
    except Exception as exc:  # suggestions are a nicety: never fail the pipeline over them
        # type only at ERROR: provider/validation messages can echo transcript text
        logger.error(
            "Speaker suggestions failed for meeting %s (%s); continuing",
            job.meeting_id, type(exc).__name__,
        )  # fmt: skip
        logger.debug("Speaker suggestion failure details", exc_info=True)
    await set_meeting(
        job.meeting_id,
        status=MeetingStatus.summarizing,
        progress=0.0,
        status_detail="Erstelle Protokoll",
    )
    await asyncio.to_thread(_enqueue_one, job.meeting_id, JobKind.summarize)


def _enqueue_one(meeting_id: str, kind: JobKind) -> None:
    """Queue a follow-up job unless one is already waiting (a re-run after a crash must not
    produce a second protocol)."""
    with Session(get_engine()) as db:
        pending = db.exec(
            select(Job.id).where(
                Job.meeting_id == meeting_id,
                Job.kind == kind,
                Job.status.in_((JobStatus.queued, JobStatus.running)),  # type: ignore[attr-defined]
            )
        ).first()
        if pending is None:
            enqueue(db, meeting_id, kind)
            db.commit()


def _mail_wanted(meeting_id: str, version: int) -> bool:
    """Mail only the first protocol (a regeneration is requested on purpose, not announced)."""
    with Session(get_engine()) as db:
        meeting = db.get(Meeting, meeting_id)
        owner = db.get(User, meeting.owner_id) if meeting else None
        return bool(version == 1 and get_settings().smtp_host and owner and owner.email_summary)


@handler(JobKind.summarize)
async def summarize_job(job: JobInfo) -> None:
    await set_meeting(
        job.meeting_id,
        status=MeetingStatus.summarizing,
        progress=0.0,
        status_detail="Erstelle Protokoll",
        error=None,
    )
    try:
        version = await summarize.summarize(job.meeting_id, ProgressReporter(job.meeting_id))
    except Exception as exc:  # LLMError, connection problems, bad config: one user message
        raise JobError(SUMMARY_FAILED_MESSAGE, f"{type(exc).__name__}: {exc}") from exc
    if version and await asyncio.to_thread(_mail_wanted, job.meeting_id, version):
        await asyncio.to_thread(_enqueue_one, job.meeting_id, JobKind.email)
    await set_meeting(job.meeting_id, status=MeetingStatus.done, progress=1.0, status_detail=None)


@handler(JobKind.email)
async def email_job(job: JobInfo) -> None:
    """Retried with backoff like any job; `_fail` keeps the meeting itself untouched."""
    try:
        await mail.send_summary(job.meeting_id)
    except mail.MailError as exc:
        if exc.code == "mail_failed":
            raise  # transient: retry with backoff
        logger.warning("No mail for meeting %s: %s", job.meeting_id, exc.code)
