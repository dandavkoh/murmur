"""Batch job: decoded audio -> NDJSON events (progress ..., then result or error).

Models are duck-typed (real: app/models.py, tests: tests/fakes.py):
    languages: frozenset[str]
    detect_language(audio) -> (language, probability)
    transcribe(audio, language, word_timestamps) -> iterator of list[Word], one list per segment
    diarize(audio, max_speakers, check) -> list[Turn]; calls check() now and then (may raise)
Live (app/live.py) additionally uses speech(), transcribe_text() and embed().
"""

import asyncio
import logging
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import numpy as np

from app.segments import Word, assign_speakers, build_segments

log = logging.getLogger(__name__)

RATE = 16000
HEARTBEAT_S = 10.0  # repeat the last progress line when nothing happens (queue, diarization)
# ponytail: one batch job at a time and one model call at a time in one process, no real
# scheduling; per-GPU workers if several GPUs or higher throughput are ever needed.
BATCH_LOCK = asyncio.Lock()


class Gpu:
    """Model calls run one at a time; pending live work goes before batch work.

    A batch job holds the GPU for its whole run but steps aside in yield_to_live(), which it
    calls between Whisper segments and pyannote steps (via check()). A live session marks a whole
    processing step as pending (live_step), so the batch job pauses once per live step instead of
    slipping in between its model calls; a live step waits for at most one batch step (~1 s).
    """

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._busy = False
        self._live = 0  # live calls waiting + live steps running

    @contextmanager
    def use(self, live: bool) -> Iterator[None]:
        with self._cond:
            self._live += live
            try:
                self._cond.wait_for(lambda: not self._busy and (live or not self._live))
            finally:
                self._live -= live
            self._busy = True
        try:
            yield
        finally:
            with self._cond:
                self._busy = False
                self._cond.notify_all()

    @contextmanager
    def live_step(self) -> Iterator[None]:
        """Batch work stays paused from the first to the last model call of a live step."""
        with self._cond:
            self._live += 1
        try:
            yield
        finally:
            with self._cond:
                self._live -= 1
                self._cond.notify_all()

    def yield_to_live(self) -> None:
        """Called by the batch job while it holds the GPU."""
        with self._cond:
            if not self._live:
                return
            self._busy = False
            self._cond.notify_all()
            self._cond.wait_for(lambda: not self._busy and not self._live)
            self._busy = True


GPU = Gpu()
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
    """Blocking, runs in a thread while BATCH_LOCK is held. Steps aside for live calls at every
    progress event and pyannote hook."""

    def step() -> None:
        check()
        GPU.yield_to_live()

    def emit_step(event: dict) -> None:
        emit(event)
        GPU.yield_to_live()

    with GPU.use(live=False):
        return _steps(models, audio, language, max_speakers, emit_step, step)


def _steps(models, audio, language: str, max_speakers: int, emit, check) -> dict:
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
            if BATCH_LOCK.locked():
                events.put_nowait(progress("queued", 0.0, total))
            async with BATCH_LOCK:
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
