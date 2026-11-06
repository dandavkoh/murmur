from datetime import timedelta

from sqlmodel import Session

from app import retention, storage
from app.config import get_settings
from app.db import get_engine
from app.models import Meeting, MeetingSource, MeetingStatus, User, utcnow
from tests.conftest import login


def _meeting(owner_id: int, status: MeetingStatus, age_days: int) -> str:
    with Session(get_engine()) as db:
        m = Meeting(
            owner_id=owner_id, title="t", source=MeetingSource.upload, status=status,
            finished_at=utcnow() - timedelta(days=age_days),
        )  # fmt: skip
        db.add(m)
        db.commit()
        storage.append_chunk(m.id, 0, b"audio")
        return m.id


def test_retention_deletes_only_old_finished_audio(client, monkeypatch):
    login(client)
    with Session(get_engine()) as db:
        uid = db.exec(User.__table__.select()).first().id
    old = _meeting(uid, MeetingStatus.done, 31)
    fresh = _meeting(uid, MeetingStatus.done, 1)
    running = _meeting(uid, MeetingStatus.transcribing, 99)
    monkeypatch.setattr(get_settings(), "audio_retention_days", 30)

    assert retention.purge_expired_audio() == 1

    assert not storage.audio_dir(old).exists()
    assert storage.audio_dir(fresh).exists() and storage.audio_dir(running).exists()
    with Session(get_engine()) as db:
        assert db.get(Meeting, old).audio_deleted_at is not None
        assert db.get(Meeting, fresh).audio_deleted_at is None
    assert retention.purge_expired_audio() == 0  # idempotent


def test_retention_zero_keeps_everything(client, monkeypatch):
    login(client)
    with Session(get_engine()) as db:
        uid = db.exec(User.__table__.select()).first().id
    old = _meeting(uid, MeetingStatus.done, 999)
    monkeypatch.setattr(get_settings(), "audio_retention_days", 0)
    assert retention.purge_expired_audio() == 0
    assert storage.audio_dir(old).exists()


def test_health_is_public_and_shallow_by_default(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_deep_health_reports_unreachable_dependencies(client, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "asr_base_url", "http://127.0.0.1:9")  # nothing listens there
    monkeypatch.setattr(s, "llm_api_base", "http://127.0.0.1:9/v1")
    r = client.get("/api/health?deep=1")
    assert r.status_code == 503
    assert r.json() == {
        "status": "degraded",
        "checks": {"db": "ok", "asr": "error", "llm": "error"},
    }
