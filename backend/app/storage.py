"""File storage under DATA_DIR (docs/architecture.md §2.4). Never touches paths outside it."""

import asyncio
import re
import shutil
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

from app.config import get_settings

_EXT_RE = re.compile(r"^[a-z0-9]{1,8}$")
MB = 1024 * 1024
_MIME_EXT = {
    "audio/webm": "webm",
    "video/webm": "webm",
    "audio/ogg": "ogg",
    "audio/wav": "wav",
    "audio/wave": "wav",
    "audio/x-wav": "wav",
    "audio/mpeg": "mp3",
    "audio/mp4": "m4a",
    "audio/x-m4a": "m4a",
    "audio/aac": "aac",
    "audio/flac": "flac",
    "video/mp4": "mp4",
}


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


def pdf_path(meeting_id: str, summary_version: int, digest: str) -> Path:
    """Cache file; `digest` covers everything the PDF shows (names, title, template ...)."""
    name = f"{_meeting_key(meeting_id)}-v{summary_version}-{digest}.pdf"
    return get_settings().data_dir / "pdf" / name


def drop_stale_pdfs(meeting_id: str, keep: Path) -> None:
    """After writing a PDF: remove the meeting's older cache files."""
    for f in keep.parent.glob(f"{_meeting_key(meeting_id)}-v*.pdf"):
        if f != keep:
            f.unlink(missing_ok=True)


def ext_for_mime(mime: str) -> str:
    """File extension for a MIME type (parameters like `;codecs=opus` are ignored)."""
    base = mime.split(";")[0].strip().lower()
    subtype = base.partition("/")[2].removeprefix("x-")
    return _MIME_EXT.get(base) or (subtype if _EXT_RE.match(subtype) else "bin")


def merged_path(meeting_id: str) -> Path:
    """Cache of all parts joined into one file (built on demand, see media.merge_parts)."""
    return audio_dir(meeting_id) / "merged.m4a"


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


async def append_stream(
    meeting_id: str, idx: int, chunks: AsyncIterator[bytes], ext: str, start_size: int
) -> int:
    """Append a streamed body to the part file after `start_size`; returns the new size.

    The file is first cut back to `start_size` (the size recorded in the DB), so a crashed earlier
    attempt leaves no tail. On any failure (too large, client gone) it is cut back again: a chunk is
    either appended completely or not at all. Raises UploadTooLargeError.
    """
    path = part_path(meeting_id, idx, ext)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("r+b" if path.exists() else "wb") as f:
        f.truncate(start_size)
        f.seek(start_size)
        budget = get_settings().max_upload_mb * MB - audio_size(meeting_id)
        written = 0
        try:
            async for data in chunks:
                written += len(data)
                if written > budget:
                    raise UploadTooLargeError(f"audio exceeds {get_settings().max_upload_mb} MB")
                await asyncio.to_thread(f.write, data)
        except BaseException:  # incl. CancelledError when the client disconnects
            f.truncate(start_size)
            raise
    return start_size + written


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
