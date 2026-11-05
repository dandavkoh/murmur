"""WhisperLiveKit client: stream the stored audio through WLK's `/asr` WebSocket.

Verified in the backend05 spike (docs/architecture.md §14):
- WLK decodes the stream itself, so we send WebM/Opus (16 kHz mono from ffmpeg); raw PCM and a WAV
  stream are NOT understood (zero lines). The audio position we have sent is read from ffmpeg's
  `-progress` output.
- Feeding unthrottled overloads the server (close code 1011, "keepalive ping timeout": WLK's
  event loop is blocked by decoding). With real speech 4x realtime and 2x realtime both gave the
  same transcript quality as the batch endpoint; unthrottled and 20x runs died. WLK's own backlog
  report (`remaining_time_*`) stayed at 0 under load in that version (newer ones add
  `remaining_time_transcription_processing`, which is used) and the end of the committed lines
  does not advance during silence, so neither is a usable brake on its own. The feed is therefore
  capped by wall clock (MAX_FEED_SPEED) and additionally paused while the reported backlog is high.
- Every server message carries the FULL list of committed `lines`; the last one is the result.
"""

import asyncio
import contextlib
import json
import logging
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

import websockets

from app.config import get_settings
from app.media import MediaToolMissingError

logger = logging.getLogger(__name__)

OPUS_BITRATE = "32k"
CHUNK_BYTES = 4096  # per WebSocket frame (~1 s of 32 kbit/s audio)
MAX_FEED_SPEED = 4.0  # the feed never runs faster than this multiple of realtime (see docstring)
LEAD_S = 30  # head start / maximum reported backlog in seconds of audio
STALL_TIMEOUT_S = 300  # no message from WLK for this long while we wait = give up
DRAIN_TIMEOUT_S = 1800  # after the last byte: WLK finishes the remaining audio
SILENCE_SPEAKER = -2  # WLK's marker for a pause

OnProgress = Callable[[float, float], Awaitable[None]]  # (transcribed_s, fed_s)


class WlkError(Exception):
    """WhisperLiveKit failed, stalled or closed the session."""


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


@dataclass
class _State:
    fed_s: float = 0.0  # audio position ffmpeg has produced so far (ffmpeg blocks on the pipe)
    transcribed_s: float = 0.0
    lines: list[dict] | None = None
    ffmpeg_errors: str = ""
    backlog_s: float = 0.0  # WLK's own report of audio waiting to be processed ...
    backlog_at_fed_s: float = 0.0  # ... measured when `fed_s` was this

    @property
    def lag_s(self) -> float:
        """Estimated seconds of audio WLK still has to process."""
        return self.backlog_s + max(self.fed_s - self.backlog_at_fed_s, 0.0)


def ws_url(base_url: str, language: str) -> str:
    url = re.sub(r"^http", "ws", base_url.rstrip("/"), count=1) + "/asr"
    return url if language == "auto" else f"{url}?language={language}"


def _seconds(ts: str) -> float:
    """`H:MM:SS(.ff)` as sent by WLK."""
    h, m, s = ts.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def speaker_label(index: int) -> str:
    """0 -> A ... 25 -> Z, then S27, S28 ..."""
    return chr(ord("A") + index) if index < 26 else f"S{index + 1}"


def normalize(lines: list[dict]) -> tuple[list[Segment], str | None]:
    """Drop silence/empty lines; relabel WLK's speaker ids as A, B ... by first appearance."""
    labels: dict[int, str] = {}
    segments: list[Segment] = []
    language: str | None = None
    for line in lines:
        text = (line.get("text") or "").strip()
        if line.get("speaker") == SILENCE_SPEAKER or not text:
            continue
        label = labels.setdefault(line.get("speaker", 1), speaker_label(len(labels)))
        language = language or line.get("detected_language")
        segments.append(Segment(_seconds(line["start"]), _seconds(line["end"]), label, text))
    return segments, language


def ffmpeg_argv(parts: list[Path]) -> list[str]:
    inputs = [arg for p in parts for arg in ("-i", str(p))]
    labels = "".join(f"[{i}:a]" for i in range(len(parts)))
    graph = f"{labels}concat=n={len(parts)}:v=0:a=1,aresample=16000,aformat=channel_layouts=mono[o]"
    return [
        "ffmpeg", "-nostdin", "-v", "error", *inputs, "-filter_complex", graph,
        "-map", "[o]", "-c:a", "libopus", "-b:a", OPUS_BITRATE, "-f", "webm", "pipe:1",
        "-progress", "pipe:2", "-nostats",
    ]  # fmt: skip


async def _feed(
    ws: websockets.ClientConnection,
    stdout: asyncio.StreamReader,
    state: _State,
    progress: asyncio.Event,
) -> None:
    """Send audio while the lead over the transcribed end is below LEAD_S."""
    started = time.monotonic()
    while chunk := await stdout.read(CHUNK_BYTES):
        ahead_s = state.fed_s - ((time.monotonic() - started) * MAX_FEED_SPEED + LEAD_S)
        if ahead_s > 0:  # wall-clock cap: WLK's own backlog report is not reliable
            await asyncio.sleep(ahead_s / MAX_FEED_SPEED)
        while state.lag_s >= LEAD_S:
            progress.clear()
            try:
                await asyncio.wait_for(progress.wait(), STALL_TIMEOUT_S)
            except TimeoutError as exc:
                raise WlkError("WLK stopped responding") from exc
        await asyncio.wait_for(ws.send(chunk), STALL_TIMEOUT_S)
    await ws.send(b"")  # end of audio


async def _read_ffmpeg_stderr(stderr: asyncio.StreamReader, state: _State) -> None:
    """`-progress` lines (`out_time_us=...`) update the position; anything else is an error text."""
    async for raw in stderr:
        line = raw.decode(errors="replace").strip()
        key, _, value = line.partition("=")
        if key == "out_time_us" and value.lstrip("-").isdigit():
            state.fed_s = max(state.fed_s, int(value) / 1_000_000)
        elif key not in _PROGRESS_KEYS and line:
            state.ffmpeg_errors = (state.ffmpeg_errors + line + " | ")[-500:]


_PROGRESS_KEYS = frozenset(
    "frame fps stream_0_0_q bitrate total_size out_time_us out_time_ms out_time dup_frames "
    "drop_frames speed progress".split()
)


async def _receive(
    ws: websockets.ClientConnection,
    state: _State,
    progress: asyncio.Event,
    on_progress: OnProgress,
) -> None:
    async for raw in ws:
        msg = json.loads(raw)
        if msg.get("type") == "ready_to_stop":
            return
        if msg.get("type") == "error" or msg.get("status") == "error":
            raise WlkError(f"WLK error: {msg.get('error')}")
        if "lines" in msg:
            state.lines = msg["lines"]
            state.transcribed_s = _seconds(state.lines[-1]["end"]) if state.lines else 0.0
            state.backlog_s = max(
                msg.get("remaining_time_transcription") or 0.0,
                # audio received but not yet run through the ASR (WLK >= 13ee851); without
                # it a 4x feed outran a LocalAgreement server (integration03: 1011 after ~1 h)
                msg.get("remaining_time_transcription_processing") or 0.0,
                msg.get("remaining_time_diarization") or 0.0,
            )
            state.backlog_at_fed_s = state.fed_s
            progress.set()
            await on_progress(max(state.transcribed_s, state.fed_s - state.lag_s), state.fed_s)
    raise WlkError("WLK closed the connection before the transcript was complete")


async def _stream(
    ws: websockets.ClientConnection, proc, state: _State, on_progress: OnProgress
) -> None:
    progress = asyncio.Event()
    feed = asyncio.create_task(_feed(ws, proc.stdout, state, progress))
    receive = asyncio.create_task(_receive(ws, state, progress, on_progress))
    try:
        await asyncio.wait({feed, receive}, return_when=asyncio.FIRST_COMPLETED)
        if feed.done():
            feed.result()  # a feed failure raises; a finished feed means: now drain
            await asyncio.wait_for(receive, DRAIN_TIMEOUT_S)  # WLK silent after EOF -> TimeoutError
        else:
            await receive  # ended before the feed: raises, or returned on ready_to_stop
    finally:
        for task in (feed, receive):
            task.cancel()
        await asyncio.gather(feed, receive, return_exceptions=True)


async def transcribe(parts: list[Path], on_progress: OnProgress) -> Transcript:
    """Transcribe the concatenated audio files; raises WlkError / MediaToolMissingError."""
    settings = get_settings()
    try:
        proc = await asyncio.create_subprocess_exec(
            *ffmpeg_argv(parts),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError as exc:
        raise MediaToolMissingError("ffmpeg not found in PATH") from exc
    state = _State()
    stderr_task = asyncio.create_task(_read_ffmpeg_stderr(proc.stderr, state))
    try:
        async with websockets.connect(
            ws_url(settings.wlk_base_url, settings.wlk_language),
            max_size=None,
            ping_interval=None,  # WLK is busy on the GPU; liveness is covered by STALL_TIMEOUT_S
        ) as ws:
            await _stream(ws, proc, state, on_progress)
        if await proc.wait() != 0:
            await stderr_task
            raise WlkError(f"ffmpeg failed: {state.ffmpeg_errors}")
        await stderr_task
    except (OSError, websockets.WebSocketException) as exc:
        raise WlkError(f"cannot talk to WLK: {exc}") from exc
    finally:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        await proc.wait()
        stderr_task.cancel()
    segments, language = normalize(state.lines or [])
    return Transcript(segments, state.fed_s, language)
