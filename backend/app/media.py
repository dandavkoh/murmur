"""ffprobe/ffmpeg helpers. Always argv lists via create_subprocess_exec, never a shell."""

import asyncio
import contextlib
import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)
FFMPEG_TIMEOUT_S = 3600  # merging a 4 h recording takes minutes at most
MERGED_BITRATE = "64k"  # speech; AAC-in-M4A plays in every browser and supports Range


class MediaError(Exception):
    """The file is not readable audio, or ffmpeg failed."""


class MediaToolMissingError(MediaError):
    """ffmpeg/ffprobe is not installed."""


async def _run(*argv: str) -> bytes:
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError as exc:
        raise MediaToolMissingError(f"{argv[0]} not found in PATH") from exc
    try:
        out, err = await asyncio.wait_for(proc.communicate(), FFMPEG_TIMEOUT_S)
    except BaseException:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        raise
    if proc.returncode != 0:
        logger.warning("%s failed (%s): %s", argv[0], proc.returncode, err.decode(errors="replace"))
        raise MediaError(f"{argv[0]} exited with {proc.returncode}")
    return out


async def probe_duration(path: Path) -> float | None:
    """Duration in seconds; None if the container does not state one (typical for MediaRecorder
    WebM). Raises MediaError if the file is not readable audio/video."""
    out = await _run(
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(path),
    )  # fmt: skip
    try:
        return float(out.strip())
    except ValueError:
        return None  # "N/A"; ponytail: the backend05 worker sets duration_s after normalizing


async def merge_parts(parts: list[Path], out: Path) -> None:
    """Join parts into one AAC/M4A file (atomically, so concurrent callers are harmless)."""
    inputs = [arg for p in parts for arg in ("-i", str(p))]
    labels = "".join(f"[{i}:a]" for i in range(len(parts)))
    tmp = out.with_name(f"{out.stem}.{os.getpid()}.{id(parts)}.tmp.m4a")
    try:
        await _run(
            "ffmpeg", "-nostdin", "-v", "error", "-y", *inputs,
            "-filter_complex", f"{labels}concat=n={len(parts)}:v=0:a=1[out]",
            "-map", "[out]", "-c:a", "aac", "-b:a", MERGED_BITRATE,
            "-movflags", "+faststart", str(tmp),
        )  # fmt: skip
        tmp.replace(out)
    finally:
        tmp.unlink(missing_ok=True)
