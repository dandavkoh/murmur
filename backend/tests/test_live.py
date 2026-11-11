"""Live preview: fake murmur-asr events, throttled snapshot, ingest immune to its failures."""

import asyncio

import pytest
from conftest import login
from fake_asr import FakeASR, run_fake_asr
from sqlmodel import Session, select

from app import live
from app.config import get_settings
from app.db import get_engine
from app.events import broadcaster
from app.models import Meeting, MeetingStatus, utcnow

CHUNK = b"\x1aE\xdf\xa3 fake webm"


@pytest.fixture
def fake():
    f = FakeASR()
    with run_fake_asr(f) as url:
        settings = get_settings()
        old = settings.asr_base_url
        settings.asr_base_url = url
        yield f
        settings.asr_base_url = old
    live._sessions.clear()
    live._tasks.clear()


@pytest.fixture
def live_id(client):
    login(client)
    meeting_id = client.post("/api/meetings", json={"source": "live", "mime": "audio/webm"}).json()[
        "id"
    ]
    yield meeting_id
    live._sessions.clear()  # before the app shuts down: its loop must not touch the test's tasks
    live._tasks.clear()


def snapshot(meeting_id: str):
    with Session(get_engine()) as s:
        return s.get(Meeting, meeting_id).live_snapshot


async def next_live(queue: asyncio.Queue) -> dict:
    while True:
        event = await asyncio.wait_for(queue.get(), 5)
        if event["event"] == "live":
            return event["data"]


async def test_live_events_and_throttled_snapshot(fake, live_id):
    fake.grow = True
    with broadcaster.subscribe(live_id) as queue:
        for seq in range(4):  # frame 2 adds only an empty segment: no new event
            live.feed(live_id, 0, seq, CHUNK)
        events = [await next_live(queue) for _ in range(3)]

    assert [len(e["segments"]) for e in events] == [1, 2, 3]
    assert events[-1]["state"] == "ok"
    assert events[0]["segments"][0] == {
        "part": 0, "start_s": 0.2, "end_s": 2.0, "speaker": "A", "text": "Good morning everyone."
    }  # fmt: skip
    assert len(snapshot(live_id)["segments"]) == 1  # only the first update fell in the 5 s window
    live.close(live_id)


async def test_snapshot_is_replayed_to_a_new_sse_client(fake, live_id):
    from app.routes.meetings import event_stream

    with broadcaster.subscribe(live_id) as queue:
        live.feed(live_id, 0, 0, CHUNK)
        await next_live(queue)
    for _ in range(50):  # the snapshot is written in a thread right after the event
        if snapshot(live_id):
            break
        await asyncio.sleep(0.05)
    stream = event_stream(live_id, owner_of(live_id))
    await anext(stream)  # status
    assert "event: live" in await asyncio.wait_for(anext(stream), 1)
    await stream.aclose()
    live.close(live_id)


async def test_asr_error_marks_preview_degraded(fake, live_id):
    fake.fail = True
    with broadcaster.subscribe(live_id) as queue:
        live.feed(live_id, 0, 0, CHUNK)
        event = await next_live(queue)

    assert event["state"] == "degraded"
    live.feed(live_id, 0, 1, CHUNK)  # no-op, must not raise
    live.close(live_id)


async def test_unreachable_asr_marks_preview_degraded(live_id, monkeypatch):
    monkeypatch.setattr(get_settings(), "asr_base_url", "http://127.0.0.1:9")
    with broadcaster.subscribe(live_id) as queue:
        live.feed(live_id, 0, 0, CHUNK)
        event = await next_live(queue)
    assert event["state"] == "degraded"
    live._sessions.clear()
    live._tasks.clear()


async def test_idle_session_is_released(fake, live_id, monkeypatch):
    monkeypatch.setattr(live, "IDLE_TIMEOUT_S", 0.2)
    with broadcaster.subscribe(live_id) as queue:
        live.feed(live_id, 0, 0, CHUNK)
        assert (await next_live(queue))["state"] == "ok"
        assert (await next_live(queue))["state"] == "degraded"
    await asyncio.wait_for(live._sessions[live_id].task, 5)  # session ended, service released
    live.close(live_id)


async def test_part_without_first_chunk_has_no_preview(fake, live_id):
    with broadcaster.subscribe(live_id) as queue:
        live.feed(live_id, 1, 5, CHUNK)  # e.g. after a server restart: no WebM header
        assert (await next_live(queue))["state"] == "degraded"
    assert fake.sessions == 0
    live._sessions.clear()
    live._tasks.clear()


async def test_new_part_opens_a_new_session_and_keeps_earlier_text(fake, live_id):
    with broadcaster.subscribe(live_id) as queue:
        live.feed(live_id, 0, 0, CHUNK)
        await next_live(queue)
        live.feed(live_id, 1, 0, CHUNK)
        event = await next_live(queue)
    assert fake.sessions == 2
    assert [s["part"] for s in event["segments"]] == [0, 1]
    live.close(live_id)


def test_ingest_continues_when_asr_is_down(client, live_id, monkeypatch):
    monkeypatch.setattr(get_settings(), "asr_base_url", "http://127.0.0.1:9")
    for seq in range(3):
        r = client.put(f"/api/meetings/{live_id}/parts/0/chunks/{seq}", content=CHUNK)
        assert (r.status_code, r.json()) == (200, {"next_seq": seq + 1})


def test_ingest_continues_when_the_preview_raises(client, live_id, monkeypatch):
    def boom(*_a):
        raise RuntimeError("preview bug")

    monkeypatch.setattr(live, "_Live", boom)
    r = client.put(f"/api/meetings/{live_id}/parts/0/chunks/0", content=CHUNK)
    assert r.status_code == 200


def test_upload_meetings_have_no_preview(client, monkeypatch):
    login(client)
    mid = client.post("/api/meetings", json={"source": "upload", "mime": "audio/wav"}).json()["id"]
    monkeypatch.setattr(live, "feed", lambda *_: pytest.fail("preview used for an upload"))
    assert client.put(f"/api/meetings/{mid}/parts/0/chunks/0", content=CHUNK).status_code == 200


async def test_sweep_finishes_only_stale_recordings(client, live_id, monkeypatch):
    client.put(f"/api/meetings/{live_id}/parts/0/chunks/0", content=CHUNK)
    other = client.post("/api/meetings", json={"source": "live", "mime": "audio/webm"}).json()["id"]

    async def fake_probe(_path):
        return 1.0

    monkeypatch.setattr("app.media.probe_duration", fake_probe)
    assert await live.sweep_stale() == 0  # both are fresh

    monkeypatch.setattr(get_settings(), "stale_recording_hours", 0)
    with Session(get_engine()) as s:  # age the meetings
        for m in s.exec(select(Meeting)):
            m.created_at = utcnow().replace(year=2020)
            s.add(m)
        s.commit()
    assert await live.sweep_stale() == 2

    with Session(get_engine()) as s:
        assert s.get(Meeting, live_id).status == MeetingStatus.queued  # had audio: pipeline
        failed = s.get(Meeting, other)  # never got a chunk
        assert (failed.status, failed.error) == (MeetingStatus.failed, live.NO_AUDIO_MESSAGE)


async def test_sweep_fails_unreadable_audio_once_instead_of_retrying(client, live_id, monkeypatch):
    from app.media import MediaError

    client.put(f"/api/meetings/{live_id}/parts/0/chunks/0", content=CHUNK)

    async def unreadable(_path):
        raise MediaError("corrupt")

    monkeypatch.setattr("app.media.probe_duration", unreadable)
    monkeypatch.setattr(get_settings(), "stale_recording_hours", 0)
    with Session(get_engine()) as s:
        m = s.get(Meeting, live_id)
        m.created_at = utcnow().replace(year=2020)
        s.add(m)
        s.commit()
    assert await live.sweep_stale() == 1
    with Session(get_engine()) as s:
        m = s.get(Meeting, live_id)
        assert (m.status, m.error) == (MeetingStatus.failed, live.UNREADABLE_AUDIO_MESSAGE)
    assert await live.sweep_stale() == 0  # not picked up again


async def test_connect_timeout_marks_preview_degraded(live_id, monkeypatch):
    def timing_out(*_a, **_k):
        raise TimeoutError("connect")

    monkeypatch.setattr("app.live.websockets.connect", timing_out)
    with broadcaster.subscribe(live_id) as queue:
        live.feed(live_id, 0, 0, CHUNK)
        assert (await next_live(queue))["state"] == "degraded"
    live._sessions.clear()
    live._tasks.clear()


async def test_chunk_racing_with_finish_opens_no_session(fake, live_id):
    live.close(live_id)  # finish/delete ran just before the chunk reached feed()
    live.feed(live_id, 0, 0, CHUNK)

    assert live_id not in live._sessions
    assert fake.sessions == 0


async def test_final_state_is_saved_when_closing(fake, live_id):
    fake.grow = True
    with broadcaster.subscribe(live_id) as queue:
        for seq in range(4):
            live.feed(live_id, 0, seq, CHUNK)
        for _ in range(3):
            await next_live(queue)
    live.close(live_id)  # the throttle kept the snapshot at 1 segment so far
    for _ in range(50):
        if len(snapshot(live_id)["segments"]) == 3:
            break
        await asyncio.sleep(0.1)
    assert len(snapshot(live_id)["segments"]) == 3


def test_failed_forward_degrades_the_preview_but_not_the_upload(client, live_id, monkeypatch):
    marked = []
    monkeypatch.setattr("app.routes.meetings._read_slice", lambda *_a: 1 / 0)
    monkeypatch.setattr(live, "mark_degraded", lambda mid, exc: marked.append(mid))

    r = client.put(f"/api/meetings/{live_id}/parts/0/chunks/0", content=CHUNK)

    assert r.status_code == 200
    assert marked == [live_id]


def owner_of(meeting_id: str) -> int:
    with Session(get_engine()) as db:
        return db.get(Meeting, meeting_id).owner_id
