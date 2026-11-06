"""WS /v1/live: live preview of one audio part (docs/roadmap-asr.md, "API" and "Verfahren").

ffmpeg decodes the incoming WebM/Opus stream to PCM; VAD cuts it into utterances at pauses. A
finished utterance is transcribed and gets a speaker by online clustering of its embedding; the
open utterance is re-transcribed as the provisional `buffer`. After every change the client gets
the full state {"type": "update", "segments": [...], "buffer": "..."}, after the end of the audio
(an empty message) {"type": "done"}, on failure {"type": "error", "message": "..."}.

Live labels are a preview; the final transcript is computed from the stored file (batch).
"""

import asyncio
import logging
import sys
from collections.abc import Callable
from typing import Any

import numpy as np
from fastapi import WebSocket, WebSocketDisconnect

from app.transcribe import GPU, RATE

log = logging.getLogger(__name__)

FFMPEG = ("ffmpeg", "-v", "error", "-i", "pipe:0", "-ac", "1", "-ar", str(RATE), "-f", "f32le")
READ_BYTES = 64 * 1024
STEP_S = 2.0  # process at least this often while audio streams in ...
SETTLE_S = 0.3  # ... and as soon as the decoder has been quiet this long (a chunk is decoded)
MIN_SILENCE_S = 0.3  # VAD: speech followed by this much silence is a finished utterance
MAX_UTTERANCE_S = 8.0  # VAD cuts longer speech (fixes text sooner, splits fast handovers)
KEEP_S = 1.0  # trailing silence kept while nobody speaks (speech may start right there)
SPEAKER_THRESHOLD = 0.45  # cosine; 0.4-0.5 was best in the asr01 spike
MIN_NEW_SPEAKER_S = 1.0  # shorter utterances never open a new speaker (embedding unreliable)
LANGUAGE_LOCK_PROB = 0.8  # auto: the first utterance this sure fixes the language
CONTEXT_SEGMENTS = 2  # earlier text given to Whisper as prompt (context, like WLK)


class DecodeError(Exception):
    pass


class Speakers:
    """Online clustering: cosine similarity against running speaker centroids; ids in order of
    first appearance."""

    def __init__(self, max_speakers: int):
        self.max = max_speakers or sys.maxsize  # 0 = automatic
        self.centroids: list[np.ndarray] = []
        self.last = 0

    def assign(self, embedding: np.ndarray, duration_s: float) -> int:
        norm = float(np.linalg.norm(embedding))
        if not np.isfinite(norm) or norm == 0:  # no usable embedding: keep the current speaker
            return self.last
        e = embedding / norm
        sims = [float(c @ e) / float(np.linalg.norm(c)) for c in self.centroids]
        best = int(np.argmax(sims)) if sims else -1
        if best < 0 or (
            sims[best] < SPEAKER_THRESHOLD
            and len(self.centroids) < self.max
            and duration_s >= MIN_NEW_SPEAKER_S
        ):
            self.centroids.append(e)
            best = len(self.centroids) - 1
        else:
            self.centroids[best] = self.centroids[best] + e
        self.last = best
        return best


def _on_gpu(fn: Callable[..., Any], *args: Any) -> Any:
    with GPU.use(live=True):
        return fn(*args)


class Session:
    """State of one live stream. Only the undecided audio (open utterance or trailing silence)
    is kept in memory."""

    def __init__(self, models: Any, language: str, max_speakers: int):
        self.models = models
        self.language = None if language == "auto" else language
        self.speakers = Speakers(max_speakers)
        self.pcm = np.zeros(0, np.float32)  # undecided audio, starts at sample self.offset
        self.offset = 0
        self.rest = b""  # bytes of an incomplete float32 sample
        self.segments: list[dict] = []
        self.buffer = ""

    def add(self, data: bytes) -> None:
        data = self.rest + data
        cut = len(data) - len(data) % 4
        self.rest = data[cut:]
        self.pcm = np.concatenate([self.pcm, np.frombuffer(data[:cut], np.float32)])

    def context(self) -> str:
        return " ".join(s["text"] for s in self.segments[-CONTEXT_SEGMENTS:])

    def state(self) -> dict:
        return {"type": "update", "segments": list(self.segments), "buffer": self.buffer}

    def _final(self, audio: np.ndarray) -> tuple[str, str, float, np.ndarray | None]:
        """Thread, GPU held: text and embedding of a finished utterance in one go."""
        text, language, prob = self.models.transcribe_text(
            audio, self.language, True, self.context()
        )
        return text, language, prob, self.models.embed(audio) if text else None

    async def _commit(self, start: int, end: int) -> None:
        audio = self.pcm[start:end]
        text, language, prob, embedding = await asyncio.to_thread(_on_gpu, self._final, audio)
        if self.language is None and prob >= LANGUAGE_LOCK_PROB:
            self.language = language
            log.info("live language %s (p=%.2f)", language, prob)
        if not text:
            return
        self.segments.append(
            {
                "start_s": round((self.offset + start) / RATE, 2),
                "end_s": round((self.offset + end) / RATE, 2),
                "speaker": self.speakers.assign(embedding, len(audio) / RATE),
                "text": text,
            }
        )

    async def step(self, final: bool) -> None:
        """Commit finished utterances, re-transcribe the open one, drop decided audio."""
        with GPU.live_step():
            await self._step(final)

    async def _step(self, final: bool) -> None:
        # VAD runs on the CPU, outside the GPU gate; Silero keeps no state between calls.
        regions = await asyncio.to_thread(self.models.speech, self.pcm) if len(self.pcm) else []
        open_ = None
        if regions and not final and regions[-1][1] > len(self.pcm) - MIN_SILENCE_S * RATE:
            open_ = regions.pop()
        for start, end in regions:
            await self._commit(start, end)
        self.buffer = ""
        if open_:
            self.buffer, _, _ = await asyncio.to_thread(
                _on_gpu,
                self.models.transcribe_text,
                self.pcm[open_[0] :],
                self.language,
                False,
                self.context(),
            )
            cut = open_[0]
        elif final:
            cut = len(self.pcm)
        else:
            cut = max(regions[-1][1] if regions else 0, len(self.pcm) - int(KEEP_S * RATE))
        self.pcm = self.pcm[cut:].copy()  # copy: release the decided audio
        self.offset += cut


async def _feed(ws: WebSocket, stdin: asyncio.StreamWriter) -> None:
    """Client -> ffmpeg until the empty message."""
    while data := await ws.receive_bytes():
        stdin.write(data)
        await stdin.drain()
    stdin.close()


async def _process(ws: WebSocket, session: Session, proc: asyncio.subprocess.Process) -> None:
    """ffmpeg -> session -> client: an update after every change."""
    sent = session.state()  # nothing to say before the first change
    pending = 0  # decoded samples not processed yet
    ended = False
    while not ended:
        try:
            timeout = SETTLE_S if pending else None
            data = await asyncio.wait_for(proc.stdout.read(READ_BYTES), timeout)
        except TimeoutError:
            data = None  # decoder quiet: process what is there
        if data == b"":
            ended = True
        elif data:
            session.add(data)
            pending += len(data) // 4
            if pending < STEP_S * RATE:
                continue
        pending = 0
        await session.step(final=ended)
        state = session.state()
        if state != sent:
            await ws.send_json(state)
            sent = state
    if await proc.wait():  # after the flush: what was decoded is not lost (truncated stream)
        raise DecodeError(f"cannot decode audio (ffmpeg exit {proc.returncode})")


async def serve(ws: WebSocket, models: Any, language: str, max_speakers: int) -> None:
    """One live session. Ends with done, error, or the client's disconnect; the ffmpeg process,
    the tasks and the audio are released in every case."""
    await ws.accept()
    if models is None:
        return await _fail(ws, "models are still loading")
    if language != "auto" and language not in models.languages:
        return await _fail(ws, f"unknown language: {language}")
    session = Session(models, language, max_speakers)
    proc = await asyncio.create_subprocess_exec(
        *FFMPEG,
        "pipe:1",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    log.info("live session started, language=%s", language)
    tasks = [
        asyncio.create_task(_feed(ws, proc.stdin)),
        asyncio.create_task(_process(ws, session, proc)),
    ]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
        for task in done:
            task.result()  # the first failure, if any
        await ws.send_json({"type": "done"})
        await ws.close()
    except WebSocketDisconnect:
        log.info("live session: client disconnected")
    except Exception as e:
        log.warning("live session failed: %s: %s", type(e).__name__, e)
        await _fail(ws, f"{type(e).__name__}: {e}"[:300])
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if proc.returncode is None:
            proc.kill()
        await proc.communicate()  # not wait(): it hangs until the undrained stdout pipe closes
        log.info(
            "live session ended: %.0f s audio, %d segments, %d speakers, language=%s",
            (session.offset + len(session.pcm)) / RATE, len(session.segments),
            len(session.speakers.centroids), session.language,
        )  # fmt: skip


async def _fail(ws: WebSocket, message: str) -> None:
    try:
        await ws.send_json({"type": "error", "message": message})
        await ws.close(1011)
    except Exception:  # noqa: S110 - the client may be gone already
        pass
