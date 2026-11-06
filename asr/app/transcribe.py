"""Batch job: decoded audio -> NDJSON events (progress ..., then result or error).

Models are duck-typed (real: app/models.py, tests: tests/fakes.py):
    languages: frozenset[str]
    detect_language(audio) -> (language, probability)
    transcribe(audio, language, word_timestamps) -> iterator of list[Word], one list per segment
    diarize(audio, max_speakers, check) -> list[Turn]; calls check() now and then (may raise)
"""

import asyncio
import logging
import threading
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import numpy as np

from app.segments import Word, assign_speakers, build_segments

log = logging.getLogger(__name__)

RATE = 16000
HEARTBEAT_S = 10.0  # repeat the last progress line when nothing happens (queue, diarization)
# ponytail: one process-wide lock = one GPU job at a time, no scheduling; per-GPU workers if
# several GPUs or higher throughput are ever needed. Live (asr03) shares this lock.
GPU_LOCK = asyncio.Lock()
_jobs: set[asyncio.Task] = set()  # strong refs: a job outlives its (disconnected) response


class DecodeError(Exception):
    pass


class Cancelled(Exception):
    """The client went away; the job stops at the next check."""


async def decode(path: Path) -> np.ndarray:
    """Any ffmpeg-readable file -> float32 mono 16 kHz."""
    proc = await asyncio.create_subprocess_exec(
        *("ffmpeg", "-nostdin", "-v", "error", "-i", str(path)),
        *("-ac", "1", "-ar", str(RATE), "-f", "f32le", "pipe:1"),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await proc.communicate()
    if proc.returncode:
        raise DecodeError(err.decode(errors="replace").strip()[-300:] or "ffmpeg failed")
    return np.frombuffer(out, np.float32).copy()  # writable: torch wants it


def progress(stage: str, done_s: float, total_s: float) -> dict:
    return {"type": "progress", "stage": stage, "done_s": round(done_s, 1), "total_s": total_s}


def _words(models, audio, language: str, emit: Callable[[dict], None], total: float) -> list:
    words: list[Word] = []
    try:
        for batch in models.transcribe(audio, language, word_timestamps=True):
            words += batch
            if batch:
                emit(progress("transcribe", batch[-1].end, total))
    except IndexError:
        # faster-whisper 1.2.1 can crash in add_word_timestamps (seen in asr01 with tuned VAD).
        # Its generator is dead then: redo the rest without word timestamps.
        done = words[-1].end if words else 0.0
        log.warning("word timestamps failed after %.1f s, continuing without", done)
        for batch in models.transcribe(audio, language, word_timestamps=False):
            batch = [w for w in batch if w.start >= done]
            words += batch
            if batch:
                emit(progress("transcribe", batch[-1].end, total))
    return words


def _work(models, audio, language: str, max_speakers: int, emit, check) -> dict:
    """Blocking, runs in a thread while GPU_LOCK is held."""
    total = round(len(audio) / RATE, 1)
    t0 = time.monotonic()
    if language == "auto":
        language, prob = models.detect_language(audio)
        log.info("language %s (p=%.2f)", language, prob)
    check()
    words = _words(models, audio, language, emit, total)
    t1 = time.monotonic()
    emit(progress("diarize", 0.0, total))
    turns = models.diarize(audio, max_speakers, check)
    segments = build_segments(words, assign_speakers(words, turns))
    log.info(
        "done: %.0f s audio, %d words, %d speakers, transcribe %.1f s, diarize %.1f s",
        total, len(words), len({s["speaker"] for s in segments}), t1 - t0, time.monotonic() - t1,
    )  # fmt: skip
    return {"type": "result", "language": language, "duration_s": total, "segments": segments}


async def run(models, audio: np.ndarray, language: str, max_speakers: int) -> AsyncIterator[dict]:
    """Events of one job. Closing the iterator (client disconnect) cancels the job."""
    loop = asyncio.get_running_loop()
    events: asyncio.Queue[dict | None] = asyncio.Queue()
    cancel = threading.Event()
    total = round(len(audio) / RATE, 1)

    def check() -> None:
        if cancel.is_set():
            raise Cancelled

    def emit(event: dict) -> None:
        check()
        loop.call_soon_threadsafe(events.put_nowait, event)

    async def job() -> None:
        try:
            if GPU_LOCK.locked():
                events.put_nowait(progress("queued", 0.0, total))
            async with GPU_LOCK:
                check()
                result = await asyncio.to_thread(
                    _work, models, audio, language, max_speakers, emit, check
                )
            events.put_nowait(result)
        except Cancelled:
            log.info("job cancelled: client disconnected")
        except Exception as e:
            log.exception("transcription failed")
            events.put_nowait({"type": "error", "message": f"{type(e).__name__}: {e}"[:300]})
        finally:
            events.put_nowait(None)

    task = asyncio.create_task(job())
    _jobs.add(task)
    task.add_done_callback(_jobs.discard)
    last = None
    try:
        while True:
            try:
                event = await asyncio.wait_for(events.get(), HEARTBEAT_S)
            except TimeoutError:
                if last is not None:
                    yield last
                continue
            if event is None:
                return
            if event["type"] == "progress":
                last = event
            yield event
    finally:
        cancel.set()
