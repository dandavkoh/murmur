"""SQLModel tables, exactly as in docs/architecture.md §3."""

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, Column, ForeignKey, Integer, String
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(UTC)  # SQLModel's UTCDateTime column stores UTC, returns aware values


def new_id() -> str:
    return str(uuid.uuid4())


def _fk(target: str, **kwargs: Any) -> Any:
    """Foreign-key column that cascades on delete (meeting/user removal cleans children)."""
    col_type = Integer if target == "user.id" else String  # must match the referenced PK type
    return Column(col_type, ForeignKey(target, ondelete="CASCADE"), **kwargs)


class MeetingSource(StrEnum):
    live = "live"
    upload = "upload"


class MeetingStatus(StrEnum):
    recording = "recording"
    uploading = "uploading"
    queued = "queued"
    transcribing = "transcribing"
    summarizing = "summarizing"
    done = "done"
    failed = "failed"


class JobKind(StrEnum):
    transcribe = "transcribe"
    speakers = "speakers"
    summarize = "summarize"
    email = "email"


class JobStatus(StrEnum):
    queued = "queued"
    running = "running"
    done = "done"
    failed = "failed"


class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    username: str = Field(unique=True, index=True)  # sAMAccountName, lowercase
    display_name: str
    email: str | None = None
    email_summary: bool = False
    created_at: datetime = Field(default_factory=utcnow)
    last_login_at: datetime | None = None
    ad_checked_at: datetime | None = None


class ApiToken(SQLModel, table=True):
    __tablename__ = "api_token"

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(sa_column=_fk("user.id", nullable=False, index=True))
    name: str
    token_hash: str = Field(
        unique=True, index=True
    )  # SHA-256 hex; the token itself is never stored
    prefix: str  # first 8 characters, for display
    created_at: datetime = Field(default_factory=utcnow)
    expires_at: datetime
    last_used_at: datetime | None = None


class Meeting(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    owner_id: int = Field(sa_column=_fk("user.id", nullable=False, index=True))
    title: str
    source: MeetingSource
    status: MeetingStatus
    status_detail: str | None = None
    progress: float = 0.0  # 0..1
    error: str | None = None
    duration_s: float | None = None
    language: str | None = None
    created_at: datetime = Field(default_factory=utcnow)
    finished_at: datetime | None = None
    audio_deleted_at: datetime | None = None
    live_snapshot: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON))


class MeetingShare(SQLModel, table=True):
    """Read-only access of another user to a meeting (architecture.md §8)."""

    __tablename__ = "meeting_share"

    meeting_id: str = Field(sa_column=_fk("meeting.id", primary_key=True))
    user_id: int = Field(sa_column=_fk("user.id", primary_key=True, index=True))
    created_at: datetime = Field(default_factory=utcnow)


class AudioPart(SQLModel, table=True):
    __tablename__ = "audio_part"

    meeting_id: str = Field(sa_column=_fk("meeting.id", primary_key=True))
    idx: int = Field(primary_key=True)
    mime: str
    next_seq: int = 0
    bytes: int = 0
    closed: bool = False


class Segment(SQLModel, table=True):
    meeting_id: str = Field(sa_column=_fk("meeting.id", primary_key=True))
    idx: int = Field(primary_key=True)
    start_s: float
    end_s: float
    speaker: str | None = None  # label "A", "B", ...
    text: str


class Speaker(SQLModel, table=True):
    meeting_id: str = Field(sa_column=_fk("meeting.id", primary_key=True))
    label: str = Field(primary_key=True)
    name: str | None = None
    suggested_name: str | None = None
    suggestion_reason: str | None = None


class Summary(SQLModel, table=True):
    meeting_id: str = Field(sa_column=_fk("meeting.id", primary_key=True))
    version: int = Field(primary_key=True)
    model: str
    content: dict[str, Any] = Field(sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(default_factory=utcnow)


class Job(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    meeting_id: str = Field(sa_column=_fk("meeting.id", nullable=False, index=True))
    kind: JobKind
    status: JobStatus = JobStatus.queued
    attempts: int = 0
    error: str | None = None
    run_after: datetime = Field(default_factory=utcnow)
    created_at: datetime = Field(default_factory=utcnow)
    started_at: datetime | None = None
    finished_at: datetime | None = None
