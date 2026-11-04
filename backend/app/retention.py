"""Audio retention (docs/architecture.md §10): hourly task deleting old raw audio.

Transcript and summary stay; only the files under audio/<id>/ go and `audio_deleted_at` is set.
"""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from datetime import timedelta

from sqlmodel import Session, col, select

from app import storage
from app.config import get_settings
from app.db import get_engine
from app.models import Meeting, MeetingStatus, utcnow

logger = logging.getLogger(__name__)

SWEEP_INTERVAL_S = 3600
# terminal states only; a failed meeting whose audio is gone answers retry with 410 audio_deleted
EXPIRABLE = (MeetingStatus.done, MeetingStatus.failed)


def purge_expired_audio() -> int:
    """Delete audio of finished meetings older than AUDIO_RETENTION_DAYS; returns the count."""
    days = get_settings().audio_retention_days
    if days <= 0:
        return 0
    now = utcnow()
    limit = now - timedelta(days=days)
    purged = 0
    with Session(get_engine()) as db:
        rows = db.exec(
            select(Meeting).where(
                col(Meeting.status).in_(EXPIRABLE),
                col(Meeting.finished_at) < limit,
                col(Meeting.audio_deleted_at).is_(None),
            )
        ).all()
        for meeting in rows:
            try:
                storage.delete_audio(meeting.id)
            except OSError:
                logger.exception("Cannot delete audio of meeting %s", meeting.id)
                continue
            meeting.audio_deleted_at = now
            db.add(meeting)
            purged += 1
        db.commit()
    if purged:
        logger.info("Retention: deleted audio of %d meeting(s)", purged)
    return purged


async def _loop() -> None:
    while True:
        try:
            await asyncio.to_thread(purge_expired_audio)
        except Exception:
            logger.exception("Retention sweep failed")
        await asyncio.sleep(SWEEP_INTERVAL_S)


@contextlib.asynccontextmanager
async def running_retention() -> AsyncIterator[None]:
    """Lifespan helper: sweep at startup, then hourly."""
    task = asyncio.create_task(_loop())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
