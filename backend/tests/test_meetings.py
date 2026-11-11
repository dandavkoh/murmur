import asyncio
import shutil
import wave
from pathlib import Path

import pytest
from conftest import login
from sqlmodel import Session, select

from app import media, storage
from app.db import get_engine
from app.models import AudioPart, Job, Meeting, MeetingStatus

SAMPLE = Path(__file__).parent / "fixtures" / "sample_speech.wav"
HAS_FFMPEG = shutil.which("ffprobe") is not None and shutil.which("ffmpeg") is not None
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe not installed")


@pytest.fixture(autouse=True)
def _wav_probe_without_ffprobe(monkeypatch):
    """Without ffprobe on the machine, read WAV durations from the header instead."""
    if HAS_FFMPEG:
        return

    async def probe(path: Path) -> float | None:
        try:
            with wave.open(str(path)) as w:
                return w.getnframes() / w.getframerate()
        except (wave.Error, EOFError) as exc:
            raise media.MediaError("not a wav") from exc

    monkeypatch.setattr(media, "probe_duration", probe)


def code(r) -> str:
    return r.json()["detail"]["code"]


def new_meeting(client, source="upload", mime="audio/wav", **extra) -> str:
    r = client.post("/api/meetings", json={"source": source, "mime": mime, **extra})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def put(client, mid, part, seq, data: bytes):
    return client.put(f"/api/meetings/{mid}/parts/{part}/chunks/{seq}", content=data)


def part_row(mid: str, idx: int = 0) -> AudioPart:
    with Session(get_engine()) as s:
        return s.get(AudioPart, (mid, idx))


# --- CRUD -------------------------------------------------------------------------------


def test_create_sets_status_by_source_and_default_title(client):
    login(client)
    live = client.post("/api/meetings", json={"source": "live", "mime": "audio/webm;codecs=opus"})
    up = client.post(
        "/api/meetings", json={"source": "upload", "mime": "audio/wav", "title": " X "}
    )
    assert live.json()["status"] == "recording" and live.json()["title"].startswith("Meeting ")
    assert up.json()["status"] == "uploading" and up.json()["title"] == "X"


def test_create_rejects_non_audio_mime(client):
    login(client)
    r = client.post("/api/meetings", json={"source": "upload", "mime": "text/html"})
    assert r.status_code == 422 and code(r) == "validation_error"


def test_list_is_paginated_newest_first_and_only_own(client):
    login(client, "alice")
    ids = [new_meeting(client, title=f"M{i}") for i in range(5)]
    login(client, "bob")
    new_meeting(client, title="bobs")
    login(client, "alice")
    first = client.get("/api/meetings?limit=2").json()
    assert [m["id"] for m in first["items"]] == [ids[4], ids[3]]
    second = client.get(f"/api/meetings?limit=2&cursor={first['next_cursor']}").json()
    third = client.get(f"/api/meetings?limit=2&cursor={second['next_cursor']}").json()
    got = [m["id"] for page in (first, second, third) for m in page["items"]]
    assert got == ids[::-1] and third["next_cursor"] is None


def test_list_search_matches_title_substring_and_treats_wildcards_literally(client):
    login(client)
    new_meeting(client, title="Weekly Sync")
    new_meeting(client, title="100% done")
    assert [m["title"] for m in client.get("/api/meetings?q=sync").json()["items"]] == [
        "Weekly Sync"
    ]
    assert [m["title"] for m in client.get("/api/meetings?q=%25").json()["items"]] == ["100% done"]


def test_invalid_cursor_is_422(client):
    login(client)
    assert code(client.get("/api/meetings?cursor=@@@")) == "invalid_cursor"


def test_patch_title(client):
    login(client)
    mid = new_meeting(client)
    assert client.patch(f"/api/meetings/{mid}", json={"title": " Neu "}).json()["title"] == "Neu"
    assert client.patch(f"/api/meetings/{mid}", json={"title": "  "}).status_code == 422


def test_delete_removes_rows_and_files(client):
    login(client)
    mid = new_meeting(client)
    put(client, mid, 0, 0, SAMPLE.read_bytes())
    client.post(f"/api/meetings/{mid}/finish")
    assert storage.audio_dir(mid).is_dir()
    assert client.delete(f"/api/meetings/{mid}").status_code == 204
    assert client.get(f"/api/meetings/{mid}").status_code == 404
    assert not storage.audio_dir(mid).exists()
    with Session(get_engine()) as s:
        assert not s.exec(select(AudioPart)).all() and not s.exec(select(Job)).all()


def test_config_is_public(client):
    r = client.get("/api/config")
    assert r.status_code == 200 and r.json() == {
        "mail_enabled": False,
        "max_upload_mb": 2048,
        "sharing_enabled": True,
        "audio_retention_days": 30,
    }


# --- chunk protocol ---------------------------------------------------------------------


def test_chunks_in_order_are_appended(client):
    login(client)
    mid = new_meeting(client)
    assert put(client, mid, 0, 0, b"aaa").json() == {"next_seq": 1}
    assert put(client, mid, 0, 1, b"bb").json() == {"next_seq": 2}
    assert storage.part_path(mid, 0, "wav").read_bytes() == b"aaabb"
    state = client.get(f"/api/meetings/{mid}/parts/0").json()
    assert state["next_seq"] == 2 and state["bytes"] == 5 and state["closed"] is False


def test_duplicate_chunk_is_200_and_changes_nothing(client):
    login(client)
    mid = new_meeting(client)
    put(client, mid, 0, 0, b"aaa")
    put(client, mid, 0, 1, b"bb")
    r = put(client, mid, 0, 0, b"zzzzzz")
    assert r.status_code == 200 and r.json() == {"next_seq": 2}
    assert storage.part_path(mid, 0, "wav").read_bytes() == b"aaabb"
    assert part_row(mid).bytes == 5


def test_gap_is_409_with_next_seq(client):
    login(client)
    mid = new_meeting(client)
    put(client, mid, 0, 0, b"aaa")
    r = put(client, mid, 0, 5, b"x")
    assert r.status_code == 409 and code(r) == "chunk_out_of_order"
    assert r.json()["detail"]["next_seq"] == 1
    assert storage.part_path(mid, 0, "wav").read_bytes() == b"aaa"


def test_empty_chunk_is_rejected_without_advancing(client):
    login(client)
    mid = new_meeting(client)
    r = put(client, mid, 0, 0, b"")
    assert r.status_code == 422 and code(r) == "empty_chunk"
    assert part_row(mid).next_seq == 0


def test_size_limit_is_413_and_leaves_no_partial_data(client, monkeypatch):
    monkeypatch.setattr(storage, "MB", 10)  # MAX_UPLOAD_MB=2048 -> 20480 bytes
    login(client)
    mid = new_meeting(client)
    put(client, mid, 0, 0, b"a" * 20000)
    r = put(client, mid, 0, 1, b"b" * 1000)
    assert r.status_code == 413 and code(r) == "upload_too_large"
    assert storage.part_path(mid, 0, "wav").stat().st_size == 20000
    assert part_row(mid).next_seq == 1


def test_second_part_closes_the_first(client):
    login(client)
    mid = new_meeting(client, source="live", mime="audio/webm;codecs=opus")
    put(client, mid, 0, 0, b"one")
    assert client.get(f"/api/meetings/{mid}/parts/1").json()["next_seq"] == 0
    assert put(client, mid, 1, 0, b"two").json() == {"next_seq": 1}
    assert part_row(mid, 0).closed is True and part_row(mid, 1).mime == "audio/webm;codecs=opus"
    assert code(put(client, mid, 0, 1, b"late")) == "part_closed"
    assert storage.part_path(mid, 1, "webm").read_bytes() == b"two"


def test_part_index_cannot_skip_ahead(client):
    login(client)
    mid = new_meeting(client)
    assert code(put(client, mid, 2, 0, b"x")) == "part_not_found"
    assert client.get(f"/api/meetings/{mid}/parts/2").status_code == 404


def test_cannot_append_after_finish(client):
    login(client)
    mid = new_meeting(client)
    put(client, mid, 0, 0, SAMPLE.read_bytes())
    client.post(f"/api/meetings/{mid}/finish")
    assert code(put(client, mid, 0, 1, b"x")) == "meeting_not_open"


# --- finish & audio ---------------------------------------------------------------------


def test_upload_as_single_chunk_then_finish_queues_transcription(client):
    login(client)
    mid = new_meeting(client)
    assert put(client, mid, 0, 0, SAMPLE.read_bytes()).status_code == 200
    r = client.post(f"/api/meetings/{mid}/finish")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "queued" and body["finished_at"] is not None
    assert body["duration_s"] == pytest.approx(3.0, abs=0.1)
    with Session(get_engine()) as s:
        jobs = s.exec(select(Job).where(Job.meeting_id == mid)).all()
        assert [(j.kind, j.status) for j in jobs] == [("transcribe", "queued")]
        assert s.get(Meeting, mid).status == MeetingStatus.queued
    assert part_row(mid).closed is True


def test_upload_in_slices_equals_single_chunk(client):
    login(client)
    data = SAMPLE.read_bytes()
    mid = new_meeting(client)
    for seq, start in enumerate(range(0, len(data), 40_000)):
        assert put(client, mid, 0, seq, data[start : start + 40_000]).status_code == 200
    assert storage.part_path(mid, 0, "wav").read_bytes() == data
    assert client.post(f"/api/meetings/{mid}/finish").json()["status"] == "queued"


def test_finish_is_idempotent_and_queues_one_job(client):
    login(client)
    mid = new_meeting(client)
    put(client, mid, 0, 0, SAMPLE.read_bytes())
    client.post(f"/api/meetings/{mid}/finish")
    assert client.post(f"/api/meetings/{mid}/finish").json()["status"] == "queued"
    with Session(get_engine()) as s:
        assert len(s.exec(select(Job)).all()) == 1


def test_finish_without_audio_is_422(client):
    login(client)
    mid = new_meeting(client)
    assert code(client.post(f"/api/meetings/{mid}/finish")) == "no_audio"
    assert client.get(f"/api/meetings/{mid}").json()["status"] == "uploading"


def test_finish_with_unreadable_audio_is_422_and_stays_open(client):
    login(client)
    mid = new_meeting(client)
    put(client, mid, 0, 0, b"this is not audio")
    assert code(client.post(f"/api/meetings/{mid}/finish")) == "audio_unreadable"
    assert client.get(f"/api/meetings/{mid}").json()["status"] == "uploading"


def test_audio_supports_range_requests(client):
    login(client)
    mid = new_meeting(client)
    data = SAMPLE.read_bytes()
    put(client, mid, 0, 0, data)
    assert code(client.get(f"/api/meetings/{mid}/audio")) == "audio_not_ready"
    client.post(f"/api/meetings/{mid}/finish")
    full = client.get(f"/api/meetings/{mid}/audio")
    assert full.status_code == 200 and full.content == data
    assert full.headers["content-type"] == "audio/wav"
    part = client.get(f"/api/meetings/{mid}/audio", headers={"Range": "bytes=10-19"})
    assert part.status_code == 206 and part.content == data[10:20]


def test_audio_after_retention_is_410(client):
    login(client)
    mid = new_meeting(client)
    put(client, mid, 0, 0, SAMPLE.read_bytes())
    client.post(f"/api/meetings/{mid}/finish")
    with Session(get_engine()) as s:
        m = s.get(Meeting, mid)
        m.audio_deleted_at = m.finished_at
        s.add(m)
        s.commit()
    assert client.get(f"/api/meetings/{mid}/audio").status_code == 410


@needs_ffmpeg
def test_two_wav_parts_are_merged_into_one_cached_file(client):
    login(client)
    mid = new_meeting(client, source="live")
    data = SAMPLE.read_bytes()
    put(client, mid, 0, 0, data)
    put(client, mid, 1, 0, data)
    meeting = client.post(f"/api/meetings/{mid}/finish").json()
    assert meeting["duration_s"] == pytest.approx(6.0, abs=0.2)
    r = client.get(f"/api/meetings/{mid}/audio")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mp4"
    assert storage.merged_path(mid).is_file()
    assert asyncio.run(media.probe_duration(storage.merged_path(mid))) == pytest.approx(
        6.0, abs=0.3
    )


@needs_ffmpeg
def test_single_webm_part_is_transcoded_for_safari(client):
    login(client)
    mid = new_meeting(client, source="live", mime="audio/webm;codecs=opus")
    put(client, mid, 0, 0, SAMPLE.read_bytes())  # ffmpeg sniffs the content, not the label
    client.post(f"/api/meetings/{mid}/finish")
    r = client.get(f"/api/meetings/{mid}/audio")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mp4"
    assert storage.merged_path(mid).is_file()


def test_transcript_lists_segments_in_order(client):
    from app.models import Segment

    login(client)
    mid = client.post("/api/meetings", json={"source": "upload", "mime": "audio/wav"}).json()["id"]
    assert client.get(f"/api/meetings/{mid}/transcript").json() == []
    with Session(get_engine()) as db:
        for idx, text in ((1, "second"), (0, "first")):
            db.add(
                Segment(meeting_id=mid, idx=idx, start_s=idx, end_s=idx + 1, speaker="A", text=text)
            )
        db.commit()
    got = client.get(f"/api/meetings/{mid}/transcript").json()
    assert [s["text"] for s in got] == ["first", "second"]
