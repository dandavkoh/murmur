import sqlite3
import uuid

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app import storage
from app.config import get_settings
from app.db import make_engine, run_migrations
from app.models import (
    ApiToken,
    Job,
    Meeting,
    MeetingSource,
    MeetingStatus,
    Segment,
    User,
    utcnow,
)

EXPECTED_TABLES = {
    "user", "api_token", "meeting", "audio_part", "segment", "speaker", "summary", "job",
}  # fmt: skip


@pytest.fixture
def engine(tmp_path):
    url = f"sqlite:///{tmp_path / 'sub' / 'test.db'}"
    run_migrations(url)
    eng = make_engine(url)
    yield eng
    eng.dispose()


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "data_dir", tmp_path / "data")
    return tmp_path / "data"


def _meeting(owner_id: int) -> Meeting:
    return Meeting(
        owner_id=owner_id, title="t", source=MeetingSource.live, status=MeetingStatus.recording
    )


def test_migration_creates_schema_on_empty_db(engine):
    insp = inspect(engine)
    assert EXPECTED_TABLES <= set(insp.get_table_names())
    assert "ad_checked_at" in {c["name"] for c in insp.get_columns("user")}


def test_sqlite_pragmas(engine):
    with engine.connect() as c:
        assert c.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert c.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert c.execute(text("PRAGMA busy_timeout")).scalar() > 0


def test_migration_is_idempotent(tmp_path):
    url = f"sqlite:///{tmp_path / 'x.db'}"
    run_migrations(url)
    run_migrations(url)


def test_crud_and_cascade(engine):
    with Session(engine) as s:
        user = User(username="alice", display_name="Alice")
        s.add(user)
        s.commit()
        meeting = _meeting(user.id)
        s.add(meeting)
        s.commit()
        s.add_all(
            [
                Segment(meeting_id=meeting.id, idx=0, start_s=0, end_s=1, text="hi"),
                Job(meeting_id=meeting.id, kind="transcribe"),
                ApiToken(
                    user_id=user.id,
                    name="pi",
                    token_hash="h",
                    prefix="abcd1234",
                    expires_at=utcnow(),
                ),  # fmt: skip
            ]
        )
        s.commit()
        meeting.live_snapshot = {"a": [1]}
        s.add(meeting)
        s.commit()
        s.refresh(meeting)
        assert meeting.live_snapshot == {"a": [1]}
        s.delete(meeting)
        s.commit()
        assert s.exec(select(Segment)).all() == []
        assert s.exec(select(Job)).all() == []


def test_foreign_keys_enforced(engine):
    with Session(engine) as s:
        s.add(_meeting(owner_id=999))
        with pytest.raises(IntegrityError):
            s.commit()


def test_append_chunk_and_size_limit(data_dir, monkeypatch):
    mid = str(uuid.uuid4())
    assert storage.append_chunk(mid, 0, b"abc") == 3
    assert storage.append_chunk(mid, 0, b"def") == 6
    assert storage.part_path(mid, 0).read_bytes() == b"abcdef"
    monkeypatch.setattr(get_settings(), "max_upload_mb", 0)
    with pytest.raises(storage.UploadTooLargeError):
        storage.append_chunk(mid, 0, b"x")
    assert storage.part_path(mid, 0).read_bytes() == b"abcdef"  # nothing written


def test_rejects_path_traversal(data_dir):
    with pytest.raises(storage.StorageError):
        storage.append_chunk("../evil", 0, b"x")
    with pytest.raises(storage.StorageError):
        storage.part_path(str(uuid.uuid4()), 0, "../x")


def test_delete_meeting_files(data_dir):
    mid, other = str(uuid.uuid4()), str(uuid.uuid4())
    storage.append_chunk(mid, 0, b"a")
    storage.append_chunk(other, 0, b"a")
    pdf = storage.pdf_path(mid, 1, "abcd1234")
    pdf.parent.mkdir(parents=True)
    pdf.write_bytes(b"%PDF")
    storage.delete_meeting_files(mid)
    assert not storage.audio_dir(mid).exists()
    assert not pdf.exists()
    assert storage.audio_dir(other).exists()


def test_app_start_creates_fresh_db(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import create_app

    db = tmp_path / "fresh" / "m.db"
    monkeypatch.setattr(get_settings(), "database_url", f"sqlite:///{db}")
    with TestClient(create_app()):
        pass
    assert "meeting" in {r[0] for r in sqlite3.connect(db).execute(
        "select name from sqlite_master")}  # fmt: skip
