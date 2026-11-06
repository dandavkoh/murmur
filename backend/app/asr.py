"""murmur-asr client (docs/roadmap-asr.md, "API").

Batch: the stored parts are joined by ffmpeg into one WebM/Opus stream (16 kHz mono), which is the
request body of `POST /v1/transcribe`; the answer is NDJSON (`progress` ... then `result` or
`error`). Closing the request cancels the job on the service. Every failure raises AsrError and goes
through the normal job retries (JOB_MAX_ATTEMPTS).

Live: `live.py` opens `WS /v1/live` per audio part (live_url, auth_headers).
"""

import asyncio
import contextlib
import json
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from app.config import get_settings
from app.media import MediaToolMissingError

OPUS_BITRATE = "32k"
CHUNK_BYTES = 64 * 1024
CONNECT_TIMEOUT_S = 10
# No NDJSON line for this long = the service is stuck. It repeats the last progress line as a
# heartbeat while a stage runs, so only a dead job stays silent.
READ_TIMEOUT_S = 600

OnProgress = Callable[[str, float, float], Awaitable[None]]  # (stage, done_s, total_s)


class AsrError(Exception):
    """murmur-asr failed, is unreachable or answered something unexpected."""


@dataclass(frozen=True)
class Segment:
    start_s: float
    end_s: float
    speaker: str  # "A", "B", ...
    text: str


@dataclass(frozen=True)
class Transcript:
    segments: list[Segment]
    duration_s: float
    language: str | None


def speaker_label(index: int) -> str:
    """0 -> A ... 25 -> Z, then S27, S28 ..."""
    return chr(ord("A") + index) if index < 26 else f"S{index + 1}"


def normalize(segments: list[dict[str, Any]]) -> list[Segment]:
    """Drop empty segments; relabel the service's speaker ids as A, B ... by first appearance."""
    labels: dict[int, str] = {}
    out: list[Segment] = []
    for seg in segments:
        text = (seg.get("text") or "").strip()
        if not text:
            continue
        label = labels.setdefault(seg.get("speaker", 0), speaker_label(len(labels)))
        out.append(Segment(float(seg["start_s"]), float(seg["end_s"]), label, text))
    return out


def auth_headers() -> dict[str, str]:
    key = get_settings().asr_api_key
    return {"Authorization": f"Bearer {key}"} if key else {}


def live_url(base_url: str, language: str) -> str:
    return re.sub(r"^http", "ws", base_url.rstrip("/"), count=1) + f"/v1/live?language={language}"


def ffmpeg_argv(parts: list[Path]) -> list[str]:
    inputs = [arg for p in parts for arg in ("-i", str(p))]
    labels = "".join(f"[{i}:a]" for i in range(len(parts)))
    graph = f"{labels}concat=n={len(parts)}:v=0:a=1,aresample=16000,aformat=channel_layouts=mono[o]"
    return [
        "ffmpeg", "-nostdin", "-v", "error", *inputs, "-filter_complex", graph,
        "-map", "[o]", "-c:a", "libopus", "-b:a", OPUS_BITRATE, "-f", "webm", "pipe:1",
    ]  # fmt: skip


async def _body(proc: asyncio.subprocess.Process) -> AsyncIterator[bytes]:
    """ffmpeg's output; a failed ffmpeg aborts the request instead of sending a cut-off file."""
    assert proc.stdout is not None and proc.stderr is not None  # noqa: S101
    while chunk := await proc.stdout.read(CHUNK_BYTES):
        yield chunk
    if await proc.wait() != 0:
        err = (await proc.stderr.read()).decode(errors="replace").strip()[-300:]
        raise AsrError(f"ffmpeg failed: {err}")


async def _post(proc: asyncio.subprocess.Process, on_progress: OnProgress) -> dict[str, Any]:
    settings = get_settings()
    timeout = httpx.Timeout(READ_TIMEOUT_S, connect=CONNECT_TIMEOUT_S)
    async with (
        httpx.AsyncClient(timeout=timeout, headers=auth_headers()) as client,
        client.stream(
            "POST",
            settings.asr_base_url.rstrip("/") + "/v1/transcribe",
            params={"language": settings.asr_language},
            content=_body(proc),
            headers={"Content-Type": "audio/webm"},
        ) as response,
    ):
        if response.status_code != 200:
            detail = (await response.aread()).decode(errors="replace")[:300]
            raise AsrError(f"murmur-asr answered {response.status_code}: {detail}")
        async for line in response.aiter_lines():
            if not line.strip():
                continue
            event = json.loads(line)
            if event.get("type") == "progress":
                await on_progress(event["stage"], event["done_s"], event["total_s"])
            elif event.get("type") == "result":
                return event
            elif event.get("type") == "error":
                raise AsrError(f"murmur-asr error: {event.get('message')}")
    raise AsrError("murmur-asr ended the response without a result")


async def transcribe(parts: list[Path], on_progress: OnProgress) -> Transcript:
    """Transcribe the concatenated audio files; raises AsrError / MediaToolMissingError."""
    try:
        proc = await asyncio.create_subprocess_exec(
            *ffmpeg_argv(parts),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError as exc:
        raise MediaToolMissingError("ffmpeg not found in PATH") from exc
    try:
        result = await _post(proc, on_progress)
        segments = normalize(result["segments"])
        return Transcript(segments, float(result["duration_s"]), result.get("language"))
    except httpx.HTTPError as exc:
        raise AsrError(f"cannot talk to murmur-asr: {type(exc).__name__}: {exc}") from exc
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise AsrError(f"unexpected answer from murmur-asr: {exc!r}") from exc
    finally:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        await proc.wait()
