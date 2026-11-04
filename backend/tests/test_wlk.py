"""wlk.py against fake_wlk.py, plus the transcribe job end to end."""

import shutil
from pathlib import Path

import pytest
from conftest import login
from fake_wlk import LINES, FakeWLK, run_fake_wlk
from sqlmodel import Session, select

from app import wlk, worker
from app.config import get_settings
from app.db import get_engine
from app.models import Job, JobKind, JobStatus, Meeting, MeetingStatus, Segment, Speaker

SAMPLE = Path(__file__).parent / "fixtures" / "sample_speech.wav"
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


@pytest.fixture
def fake():
    f = FakeWLK()
    with run_fake_wlk(f) as url:
        settings = get_settings()
        old = settings.wlk_base_url
        settings.wlk_base_url = url
        yield f
        settings.wlk_base_url = old


async def noop(_done: float, _fed: float) -> None:
    return None


def test_normalize_relabels_by_first_appearance_and_drops_silence():
    lines = [
        {"speaker": 3, "text": " Hi", "start": "0:00:01.00", "end": "0:00:02.00"},
        {"speaker": -2, "text": "", "start": "0:00:02.00", "end": "0:00:03.00"},
        {"speaker": 1, "text": " Hello", "start": "0:00:03.00", "end": "1:00:04.50"},
        {"speaker": 3, "text": "  ", "start": "0:00:05.00", "end": "0:00:06.00"},
        {"speaker": 3, "text": "Bye", "start": "0:00:06.00", "end": "0:00:07.00"},
    ]

    segments, _ = wlk.normalize(lines)

    assert [(s.speaker, s.text) for s in segments] == [("A", "Hi"), ("B", "Hello"), ("A", "Bye")]
    assert segments[1].end_s == 3604.5


def test_speaker_label_beyond_z():
    assert [wlk.speaker_label(i) for i in (0, 25, 26)] == ["A", "Z", "S27"]


def test_ws_url():
    assert wlk.ws_url("http://h:9020/", "auto") == "ws://h:9020/asr"
    assert wlk.ws_url("https://h", "de") == "wss://h/asr?language=de"


@needs_ffmpeg
async def test_transcribe_streams_file_and_normalizes(fake):
    result = await wlk.transcribe([SAMPLE], noop)

    assert [(s.speaker, s.text) for s in result.segments] == [
        ("A", "Good morning everyone."),
        ("B", "Thank you, I agree."),
        ("A", "Then it is decided."),
    ]
    assert result.duration_s == pytest.approx(3.0, abs=0.3)
    assert fake.received > 0  # the audio really went over the WebSocket


@needs_ffmpeg
async def test_transcribe_joins_several_parts(fake):
    result = await wlk.transcribe([SAMPLE, SAMPLE], noop)
    assert result.duration_s == pytest.approx(6.0, abs=0.5)


@needs_ffmpeg
async def test_transcribe_reports_progress(fake):
    seen = []

    async def record(done: float, fed: float) -> None:
        seen.append((done, fed))

    await wlk.transcribe([SAMPLE], record)

    assert seen
    assert seen[-1][0] == pytest.approx(5.3)  # end of the last line


@needs_ffmpeg
async def test_wlk_error_message_raises(fake):
    fake.fail = True
    with pytest.raises(wlk.WlkError, match="boom"):
        await wlk.transcribe([SAMPLE], noop)


@needs_ffmpeg
async def test_wlk_unreachable_raises(monkeypatch):
    monkeypatch.setattr(get_settings(), "wlk_base_url", "http://127.0.0.1:9")
    with pytest.raises(wlk.WlkError):
        await wlk.transcribe([SAMPLE], noop)


# --- the job -------------------------------------------------------------------------------


def upload_and_finish(client) -> str:
    login(client)
    mid = client.post("/api/meetings", json={"source": "upload", "mime": "audio/wav"}).json()["id"]
    client.put(f"/api/meetings/{mid}/parts/0/chunks/0", content=SAMPLE.read_bytes())
    assert client.post(f"/api/meetings/{mid}/finish").json()["status"] == "queued"
    return mid


@needs_ffmpeg
async def test_transcribe_job_stores_segments_speakers_and_chains(client, fake):
    mid = upload_and_finish(client)

    await worker.run_job(worker.claim())

    with Session(get_engine()) as s:
        segs = s.exec(select(Segment).where(Segment.meeting_id == mid).order_by(Segment.idx)).all()
        assert [(g.speaker, g.text) for g in segs] == [
            ("A", "Good morning everyone."),
            ("B", "Thank you, I agree."),
            ("A", "Then it is decided."),
        ]
        assert {sp.label for sp in s.exec(select(Speaker)).all()} == {"A", "B"}
        meeting = s.get(Meeting, mid)
        assert meeting.status == MeetingStatus.summarizing
        assert meeting.duration_s == pytest.approx(3.0, abs=0.3)
        chained = s.exec(select(Job).where(Job.kind == JobKind.speakers)).one()
        assert chained.status == JobStatus.queued

    await worker.run_job(worker.claim())  # the speakers stub finishes the meeting
    with Session(get_engine()) as s:
        assert s.get(Meeting, mid).status == MeetingStatus.done


@needs_ffmpeg
async def test_rerun_replaces_segments_instead_of_duplicating(client, fake):
    mid = upload_and_finish(client)
    await worker.run_job(worker.claim())
    with Session(get_engine()) as s:  # simulate a retry of the same transcription
        s.add(Job(meeting_id=mid, kind=JobKind.transcribe))
        s.commit()
    while (job := worker.claim()) and job.kind != JobKind.transcribe:
        await worker.run_job(job)
    await worker.run_job(job)

    with Session(get_engine()) as s:
        assert len(s.exec(select(Segment).where(Segment.meeting_id == mid)).all()) == len(
            [line for line in LINES if line["speaker"] != -2]
        )


@needs_ffmpeg
async def test_wlk_failure_requeues_and_marks_meeting(client, fake):
    fake.fail = True
    mid = upload_and_finish(client)

    await worker.run_job(worker.claim())

    with Session(get_engine()) as s:
        job = s.exec(select(Job)).one()
        assert (job.status, job.attempts) == (JobStatus.queued, 1)
        meeting = s.get(Meeting, mid)
        assert meeting.status == MeetingStatus.queued
        assert "Neuer Versuch" in meeting.status_detail


@needs_ffmpeg
async def test_silent_wlk_after_eof_times_out_instead_of_hanging(fake, monkeypatch):
    monkeypatch.setattr(wlk, "DRAIN_TIMEOUT_S", 0.5)
    fake.hold.clear()  # WLK never sends ready_to_stop
    try:
        with pytest.raises(wlk.WlkError):
            await wlk.transcribe([SAMPLE], noop)
    finally:
        fake.hold.set()
