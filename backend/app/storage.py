"""File storage under DATA_DIR (docs/architecture.md §2.4). Never touches paths outside it."""

import re
import shutil
import uuid
from pathlib import Path

from app.config import get_settings

_EXT_RE = re.compile(r"^[a-z0-9]{1,8}$")
MB = 1024 * 1024


class StorageError(Exception):
    """Invalid meeting id / extension."""


class UploadTooLargeError(StorageError):
    """The meeting's audio would exceed MAX_UPLOAD_MB."""


def _meeting_key(meeting_id: str) -> str:
    try:
        return str(uuid.UUID(meeting_id))  # also blocks path traversal
    except ValueError as exc:
        raise StorageError(f"invalid meeting id: {meeting_id!r}") from exc


def audio_dir(meeting_id: str) -> Path:
    return get_settings().data_dir / "audio" / _meeting_key(meeting_id)


def part_path(meeting_id: str, idx: int, ext: str = "webm") -> Path:
    if not _EXT_RE.match(ext) or idx < 0:
        raise StorageError("invalid part index or extension")
    return audio_dir(meeting_id) / f"part-{idx:03d}.{ext}"


def pdf_path(meeting_id: str, summary_version: int) -> Path:
    return get_settings().data_dir / "pdf" / f"{_meeting_key(meeting_id)}-v{summary_version}.pdf"


def audio_size(meeting_id: str) -> int:
    d = audio_dir(meeting_id)
    return sum(f.stat().st_size for f in d.iterdir() if f.is_file()) if d.is_dir() else 0


def append_chunk(meeting_id: str, idx: int, data: bytes, ext: str = "webm") -> int:
    """Append `data` to the part file; returns the part's new size in bytes.

    Raises UploadTooLargeError (nothing written) if the meeting's audio would exceed MAX_UPLOAD_MB.
    """
    if audio_size(meeting_id) + len(data) > get_settings().max_upload_mb * MB:
        raise UploadTooLargeError(f"audio exceeds {get_settings().max_upload_mb} MB")
    path = part_path(meeting_id, idx, ext)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as f:
        f.write(data)
    return path.stat().st_size


def delete_audio(meeting_id: str) -> None:
    """Remove only the raw audio (retention); transcript and PDFs stay."""
    shutil.rmtree(audio_dir(meeting_id), ignore_errors=True)


def delete_meeting_files(meeting_id: str) -> None:
    """Remove audio and all cached PDFs of a meeting."""
    delete_audio(meeting_id)
    pdf_dir = get_settings().data_dir / "pdf"
    if pdf_dir.is_dir():
        for f in pdf_dir.glob(f"{_meeting_key(meeting_id)}-v*.pdf"):
            f.unlink(missing_ok=True)
