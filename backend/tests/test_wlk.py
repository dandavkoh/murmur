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
from app.models import (
    Job,
    JobKind,
    JobStatus,
    Meeting,
    MeetingStatus,
    Segment,
    Speaker,
    utcnow,
)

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

    await worker.run_job(worker.claim())  # speakers -> queues summarize
    await worker.run_job(worker.claim())  # summarize finishes the meeting (empty fake reply)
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


@needs_ffmpeg
async def test_empty_transcript_is_rerequested_once_wlk_answers(client, fake):
    fake.empty_sessions = 1  # WLK's first answer is empty, the second is fine
    mid = upload_and_finish(client)

    await worker.run_job(worker.claim())

    assert fake.sessions == 2
    with Session(get_engine()) as s:
        assert len(s.exec(select(Segment).where(Segment.meeting_id == mid)).all()) == 3


@needs_ffmpeg
async def test_permanently_empty_transcript_fails_with_no_speech_message(client, fake):
    fake.empty_sessions = 10**6
    mid = upload_and_finish(client)
    for _ in range(get_settings().job_max_attempts):
        with Session(get_engine()) as s:  # skip the backoff between attempts
            for j in s.exec(select(Job)).all():
                j.run_after = utcnow()
                s.add(j)
            s.commit()
        await worker.run_job(worker.claim())

    with Session(get_engine()) as s:
        meeting = s.get(Meeting, mid)
        assert meeting.status == MeetingStatus.failed
        assert meeting.error == worker.NO_SPEECH_MESSAGE
        assert s.exec(select(Segment)).all() == []
    assert fake.sessions == get_settings().job_max_attempts * (worker.SUSPECT_RERUNS + 1)


def seg(start: float, end: float, chars_per_s: float = 12.0) -> wlk.Segment:
    return wlk.Segment(start, end, "A", "x" * int((end - start) * chars_per_s))


def test_suspicious_means_empty_or_cut_off_on_long_audio():
    assert worker._suspicious(wlk.Transcript([], 10, None))
    assert not worker._suspicious(wlk.Transcript([seg(0, 5)], 10, None))
    assert worker._suspicious(wlk.Transcript([seg(0, 100)], 600, None))
    assert not worker._suspicious(wlk.Transcript([seg(0, 500)], 600, None))


def test_suspicious_when_text_covers_only_a_middle_part():
    # integration03, server restart run: the accepted transcript held only 3:32-8:01 of 10 min
    assert worker._suspicious(wlk.Transcript([seg(212, 330), seg(330, 481)], 600, None))
    # pauses between turns are fine
    turns = [seg(t, t + 50) for t in range(0, 600, 60)]
    assert not worker._suspicious(wlk.Transcript(turns, 600, None))


def test_suspicious_when_a_long_segment_holds_almost_no_text():
    # integration03, 3 h run: one segment from 2:19 min to 2:25:55 h with a single sentence
    stalled = wlk.Segment(139, 8755, "A", "Aber gut, das ist jetzt nicht unser Thema.")
    assert worker._suspicious(wlk.Transcript([seg(1, 134), stalled, seg(8755, 10444)], 10883, None))
    # a long monologue at normal speed is not a stall
    assert not worker._suspicious(wlk.Transcript([seg(0, 300)], 300, None))
