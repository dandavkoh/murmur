"""asr.py against fake_asr.py, plus the transcribe job end to end."""

import shutil
from pathlib import Path

import pytest
from conftest import login
from fake_asr import SEGMENTS, FakeASR, run_fake_asr
from sqlmodel import Session, select

from app import asr, worker
from app.config import Settings, get_settings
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
EXPECTED = [
    ("A", "Good morning everyone."),
    ("B", "Thank you, I agree."),
    ("A", "Then it is decided."),
]


@pytest.fixture
def fake(monkeypatch):
    f = FakeASR()
    with run_fake_asr(f) as url:
        monkeypatch.setattr(get_settings(), "asr_base_url", url)
        yield f


async def noop(_stage: str, _done: float, _total: float) -> None:
    return None


def test_normalize_relabels_by_first_appearance_and_drops_empty_text():
    segments = asr.normalize(
        [
            {"start_s": 1.0, "end_s": 2.0, "speaker": 3, "text": " Hi"},
            {"start_s": 3.0, "end_s": 3604.5, "speaker": 0, "text": " Hello"},
            {"start_s": 5.0, "end_s": 6.0, "speaker": 3, "text": "  "},
            {"start_s": 6.0, "end_s": 7.0, "speaker": 3, "text": "Bye"},
        ]
    )

    assert [(s.speaker, s.text) for s in segments] == [("A", "Hi"), ("B", "Hello"), ("A", "Bye")]
    assert segments[1].end_s == 3604.5


def test_speaker_label_beyond_z():
    assert [asr.speaker_label(i) for i in (0, 7, 25, 26)] == ["A", "H", "Z", "S27"]


def test_live_url():
    assert asr.live_url("http://h:9022/", "auto") == "ws://h:9022/v1/live?language=auto"
    assert asr.live_url("https://h", "de") == "wss://h/v1/live?language=de"


def test_wlk_variables_are_read_as_aliases(monkeypatch):
    monkeypatch.setenv("WLK_BASE_URL", "http://old:9020")
    monkeypatch.setenv("WLK_LANGUAGE", "de")
    s = Settings(_env_file=None)  # type: ignore[call-arg]  # a local .env must not interfere
    assert (s.asr_base_url, s.asr_language) == ("http://old:9020", "de")

    monkeypatch.setenv("ASR_BASE_URL", "http://new:9022")
    assert Settings(_env_file=None).asr_base_url == "http://new:9022"  # type: ignore[call-arg]


def test_asr_in_env_file_beats_wlk_in_environment(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("ASR_BASE_URL=http://new:9022\n")
    monkeypatch.setenv("WLK_BASE_URL", "http://old:9020")
    s = Settings(_env_file=env_file)  # type: ignore[call-arg]
    assert s.asr_base_url == "http://new:9022"


@needs_ffmpeg
async def test_transcribe_streams_file_and_normalizes(fake):
    result = await asr.transcribe([SAMPLE], noop)

    assert [(s.speaker, s.text) for s in result.segments] == EXPECTED
    assert result.duration_s == pytest.approx(3.0, abs=0.3)
    assert result.language == "en"
    assert fake.received > 0  # the audio really went to the service
    assert fake.queries == [{"language": "auto"}]
    assert fake.auth == [None]  # no ASR_API_KEY: no header


@needs_ffmpeg
async def test_api_key_and_language_are_sent(fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "asr_api_key", "k3y")
    monkeypatch.setattr(get_settings(), "asr_language", "de")
    await asr.transcribe([SAMPLE], noop)
    assert fake.auth == ["Bearer k3y"]
    assert fake.queries == [{"language": "de"}]


@needs_ffmpeg
async def test_transcribe_joins_several_parts(fake):
    result = await asr.transcribe([SAMPLE, SAMPLE], noop)
    assert result.duration_s == pytest.approx(6.0, abs=0.5)


@needs_ffmpeg
async def test_transcribe_reports_progress_stages(fake):
    seen = []

    async def record(stage: str, done: float, total: float) -> None:
        seen.append((stage, done, total))

    await asr.transcribe([SAMPLE], record)

    assert [(stage, done) for stage, done, _ in seen] == [("transcribe", 1.5), ("diarize", 0.0)]
    assert seen[0][2] == pytest.approx(3.0, abs=0.3)


@needs_ffmpeg
async def test_error_event_raises(fake):
    fake.fail = True
    with pytest.raises(asr.AsrError, match="boom"):
        await asr.transcribe([SAMPLE], noop)


@needs_ffmpeg
async def test_http_error_status_raises(fake):
    fake.status = 503
    with pytest.raises(asr.AsrError, match="503"):
        await asr.transcribe([SAMPLE], noop)


@needs_ffmpeg
async def test_unreachable_service_raises(monkeypatch):
    monkeypatch.setattr(get_settings(), "asr_base_url", "http://127.0.0.1:9")
    with pytest.raises(asr.AsrError):
        await asr.transcribe([SAMPLE], noop)


@needs_ffmpeg
async def test_unreadable_audio_fails_without_a_result(fake, tmp_path):
    broken = tmp_path / "broken.webm"
    broken.write_bytes(b"not audio at all")
    with pytest.raises(asr.AsrError, match="ffmpeg"):
        await asr.transcribe([broken], noop)


def test_deep_health_reports_asr_only_when_models_are_ready(client, fake):
    assert client.get("/api/health?deep=1").json()["checks"]["asr"] == "ok"
    fake.ready = False
    assert client.get("/api/health?deep=1").json()["checks"]["asr"] == "error"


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
        assert [(g.speaker, g.text) for g in segs] == EXPECTED
        assert {sp.label for sp in s.exec(select(Speaker)).all()} == {"A", "B"}
        meeting = s.get(Meeting, mid)
        assert meeting.status == MeetingStatus.summarizing
        assert meeting.duration_s == pytest.approx(3.0, abs=0.3)
        assert meeting.language == "en"
        chained = s.exec(select(Job).where(Job.kind == JobKind.speakers)).one()
        assert chained.status == JobStatus.queued

    await worker.run_job(worker.claim())  # speakers -> queues summarize
    await worker.run_job(worker.claim())  # summarize finishes the meeting (empty fake reply)
    with Session(get_engine()) as s:
        assert s.get(Meeting, mid).status == MeetingStatus.done


@needs_ffmpeg
async def test_transcribe_job_shows_progress_then_speaker_detection(client, fake, monkeypatch):
    monkeypatch.setattr(worker, "PROGRESS_EVENT_INTERVAL_S", 0)
    details = []
    real = worker.set_meeting

    async def record(meeting_id, **fields):
        if "status_detail" in fields:
            details.append((fields.get("progress"), fields["status_detail"]))
        await real(meeting_id, **fields)

    monkeypatch.setattr(worker, "set_meeting", record)
    upload_and_finish(client)

    await worker.run_job(worker.claim())

    assert any(d.startswith("Transkribiere 00:00:01 / 00:00:0") for _, d in details)
    assert (worker.TRANSCRIBE_SHARE, "Erkenne Sprecher") in details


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
        stored = s.exec(select(Segment).where(Segment.meeting_id == mid)).all()
        assert len(stored) == len([g for g in SEGMENTS if g["text"].strip()])


@needs_ffmpeg
async def test_asr_failure_requeues_and_marks_meeting(client, fake):
    fake.fail = True
    mid = upload_and_finish(client)

    await worker.run_job(worker.claim())

    with Session(get_engine()) as s:
        job = s.exec(select(Job)).one()
        assert (job.status, job.attempts) == (JobStatus.queued, 1)
        assert "boom" in job.error
        meeting = s.get(Meeting, mid)
        assert meeting.status == MeetingStatus.queued
        assert "Neuer Versuch" in meeting.status_detail


@needs_ffmpeg
async def test_empty_transcript_fails_with_no_speech_message(client, fake):
    fake.empty = True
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
    assert fake.jobs == get_settings().job_max_attempts  # one request per attempt, no re-requests
