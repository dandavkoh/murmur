"""Job queue: atomic claim, restart recovery, retry/backoff, retry route, SSE stream."""

import asyncio
import json
from datetime import timedelta

import pytest
from conftest import login
from sqlmodel import Session, select

from app import worker
from app.config import get_settings
from app.db import get_engine
from app.events import broadcaster
from app.models import Job, JobKind, JobStatus, Meeting, MeetingStatus, utcnow
from app.routes.meetings import event_stream


@pytest.fixture
def meeting_id(client) -> str:
    login(client)
    return client.post("/api/meetings", json={"source": "upload", "mime": "audio/wav"}).json()["id"]


def add_job(meeting_id: str, **kw) -> int:
    with Session(get_engine()) as s:
        job = Job(meeting_id=meeting_id, kind=JobKind.transcribe, **kw)
        s.add(job)
        s.commit()
        return job.id


def job_row(job_id: int) -> Job:
    with Session(get_engine()) as s:
        return s.get(Job, job_id)


def meeting_row(meeting_id: str) -> Meeting:
    with Session(get_engine()) as s:
        return s.get(Meeting, meeting_id)


def test_claim_takes_oldest_due_job_once(meeting_id):
    future = add_job(meeting_id, run_after=utcnow() + timedelta(hours=1))
    first = add_job(meeting_id)
    second = add_job(meeting_id)

    assert worker.claim().id == first
    assert worker.claim().id == second
    assert worker.claim() is None  # the third one is not due yet
    assert job_row(first).status == JobStatus.running
    assert job_row(future).status == JobStatus.queued


def test_recover_requeues_running_job_and_counts_attempt(meeting_id):
    job_id = add_job(meeting_id, status=JobStatus.running)

    assert worker.recover_interrupted() == 1

    job = job_row(job_id)
    assert (job.status, job.attempts) == (JobStatus.queued, 1)
    assert job.run_after <= utcnow()  # no backoff for a crash
    assert worker.claim().id == job_id


def test_recover_fails_job_after_max_attempts(meeting_id):
    job_id = add_job(meeting_id, status=JobStatus.running, attempts=2)  # JOB_MAX_ATTEMPTS = 3

    worker.recover_interrupted()

    assert job_row(job_id).status == JobStatus.failed
    m = meeting_row(meeting_id)
    assert m.status == MeetingStatus.failed
    assert m.error


async def test_failing_handler_backs_off_then_fails(meeting_id, monkeypatch):
    calls = []

    async def boom(job):
        calls.append(job.id)
        raise RuntimeError("asr down")

    monkeypatch.setitem(worker.HANDLERS, JobKind.transcribe, boom)
    job_id = add_job(meeting_id)

    await worker.run_job(worker.claim())
    job = job_row(job_id)
    assert (job.status, job.attempts) == (JobStatus.queued, 1)
    assert job.run_after > utcnow() + timedelta(seconds=worker.BACKOFF_BASE_S)  # 30 s * 2**1
    assert "asr down" in job.error
    assert worker.claim() is None  # still backing off

    for _ in range(2):
        with Session(get_engine()) as s:
            j = s.get(Job, job_id)
            j.run_after = utcnow()
            s.add(j)
            s.commit()
        await worker.run_job(worker.claim())

    assert job_row(job_id).status == JobStatus.failed
    assert meeting_row(meeting_id).status == MeetingStatus.failed
    assert len(calls) == 3


async def test_successful_handler_marks_job_done(meeting_id, monkeypatch):
    async def ok(job):
        await worker.set_meeting(job.meeting_id, status=MeetingStatus.done, progress=1.0)

    monkeypatch.setitem(worker.HANDLERS, JobKind.transcribe, ok)
    job_id = add_job(meeting_id)

    with broadcaster.subscribe(meeting_id) as queue:
        await worker.run_job(worker.claim())
        event = queue.get_nowait()

    assert job_row(job_id).status == JobStatus.done
    assert event["event"] == "status"
    assert event["data"]["status"] == "done"


def test_retry_route_requeues_failed_meeting(client, meeting_id):
    job_id = add_job(meeting_id, status=JobStatus.failed, attempts=3)
    with Session(get_engine()) as s:
        m = s.get(Meeting, meeting_id)
        m.status, m.error = MeetingStatus.failed, "x"
        s.add(m)
        s.commit()

    r = client.post(f"/api/meetings/{meeting_id}/retry")

    assert r.status_code == 200
    assert r.json()["status"] == "queued"
    assert r.json()["error"] is None
    job = job_row(job_id)
    assert (job.status, job.attempts) == (JobStatus.queued, 0)


def test_retry_route_rejects_meeting_that_has_not_failed(client, meeting_id):
    r = client.post(f"/api/meetings/{meeting_id}/retry")
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "not_failed"


async def test_event_stream_sends_snapshot_then_events(meeting_id):
    stream = event_stream(meeting_id, owner_of(meeting_id))
    first = await anext(stream)
    assert first.startswith("event: status\n")
    assert json.loads(first.split("data: ")[1])["status"] == "uploading"  # fresh upload meeting

    broadcaster.publish(meeting_id, "status", {"status": "transcribing", "progress": 0.5})
    second = await asyncio.wait_for(anext(stream), 1)
    assert json.loads(second.split("data: ")[1])["progress"] == 0.5
    await stream.aclose()


async def test_event_stream_heartbeat(meeting_id, monkeypatch):
    monkeypatch.setattr("app.routes.meetings.SSE_HEARTBEAT_S", 0.05)
    stream = event_stream(meeting_id, owner_of(meeting_id))
    await anext(stream)
    assert await asyncio.wait_for(anext(stream), 1) == ": ping\n\n"
    await stream.aclose()


async def test_worker_loop_runs_queued_job(meeting_id, monkeypatch):
    done = asyncio.Event()

    async def ok(job):
        done.set()

    monkeypatch.setitem(worker.HANDLERS, JobKind.transcribe, ok)
    monkeypatch.setattr(worker, "POLL_INTERVAL_S", 0.05)
    monkeypatch.setenv("WORKER_ENABLED", "true")
    get_settings.cache_clear()
    try:
        add_job(meeting_id)
        async with worker.running_workers():
            await asyncio.wait_for(done.wait(), 5)
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


async def test_failing_job_whose_meeting_was_deleted_does_not_kill_the_loop(
    client, meeting_id, monkeypatch
):
    async def boom(job):
        client.delete(f"/api/meetings/{job.meeting_id}")  # cascades the job row away
        raise RuntimeError("x")

    monkeypatch.setitem(worker.HANDLERS, JobKind.transcribe, boom)
    add_job(meeting_id)

    await worker.run_job(worker.claim())  # must not raise


async def test_loop_survives_unexpected_errors(monkeypatch):
    calls = []

    def flaky_claim():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("database is locked")
        return None

    monkeypatch.setattr(worker, "claim", flaky_claim)
    monkeypatch.setattr(worker, "POLL_INTERVAL_S", 0.01)
    task = asyncio.create_task(worker._loop())
    await asyncio.sleep(0.2)
    task.cancel()

    assert len(calls) > 1  # kept polling after the error


def test_double_retry_creates_no_second_job(client, meeting_id):
    add_job(meeting_id, status=JobStatus.failed, attempts=3)
    with Session(get_engine()) as s:
        m = s.get(Meeting, meeting_id)
        m.status = MeetingStatus.failed
        s.add(m)
        s.commit()

    assert client.post(f"/api/meetings/{meeting_id}/retry").status_code == 200
    assert client.post(f"/api/meetings/{meeting_id}/retry").status_code == 409
    with Session(get_engine()) as s:
        assert len(s.exec(select(Job)).all()) == 1


def owner_of(meeting_id: str) -> int:
    with Session(get_engine()) as db:
        return db.get(Meeting, meeting_id).owner_id
