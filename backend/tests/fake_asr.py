"""Minimal fake murmur-asr (GET /health, POST /v1/transcribe, WS /v1/live) for tests and e2e.

Same wire format as asr/app/main.py: the batch answer is NDJSON (`progress` lines, then `result`
or `error`); the live session sends the full state as `update` after every audio frame and `done`
after the client's empty frame. Speaker ids are ints starting at 0.
"""

import asyncio
import contextlib
import json
import socket
import subprocess
import threading
from collections.abc import AsyncIterator, Iterator

import uvicorn
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, StreamingResponse

SEGMENTS = [
    {"start_s": 0.2, "end_s": 2.0, "speaker": 0, "text": " Good morning everyone."},
    {"start_s": 2.0, "end_s": 2.5, "speaker": 0, "text": " "},  # dropped by normalize()
    {"start_s": 2.5, "end_s": 4.0, "speaker": 1, "text": " Thank you, I agree."},
    {"start_s": 4.0, "end_s": 5.3, "speaker": 0, "text": " Then it is decided."},
]
RATE = 16000


def _duration(audio: bytes) -> float:
    """Decode like murmur-asr does; raises CalledProcessError on unreadable audio."""
    argv = ["ffmpeg", "-v", "error", "-i", "pipe:0", "-ac", "1", "-ar", str(RATE), "-f", "s16le"]
    pcm = subprocess.run([*argv, "pipe:1"], input=audio, capture_output=True, check=True)  # noqa: S603
    return round(len(pcm.stdout) / 2 / RATE, 1)


class FakeASR:
    """Behaviour switches the tests flip; `received` records the audio bytes that arrived."""

    def __init__(self) -> None:
        self.segments = SEGMENTS
        self.received = 0  # audio bytes received (batch body + live frames)
        self.jobs = 0  # POST /v1/transcribe calls
        self.sessions = 0  # WS /v1/live sessions
        self.hold = threading.Event()  # tests clear it to keep a job/session open (kill tests)
        self.hold.set()
        self.empty = False  # the result has no segments
        self.fail = False  # batch: an error event; live: error on the first frame, close 1011
        self.status = 200  # batch: answer with this HTTP status instead (e.g. 503)
        self.grow = False  # live frame n answers with the first n segments
        self.ready = True  # /health: models loaded
        self.queries: list[dict[str, str]] = []
        self.auth: list[str | None] = []

    def app(self) -> FastAPI:
        app = FastAPI()

        @app.get("/health")
        async def health() -> dict:
            return {"status": "ok", "ready": self.ready, "model": "fake", "max_speakers": 4}

        @app.post("/v1/transcribe")
        async def transcribe(request: Request):  # noqa: ANN202
            self.jobs += 1
            self.queries.append(dict(request.query_params))
            self.auth.append(request.headers.get("authorization"))
            audio = b""
            async for chunk in request.stream():
                audio += chunk
            self.received += len(audio)
            if self.status != 200:
                return JSONResponse({"detail": "fake failure"}, status_code=self.status)
            try:
                total = await asyncio.to_thread(_duration, audio)
            except subprocess.CalledProcessError:
                return JSONResponse({"detail": "cannot decode audio"}, status_code=400)

            async def lines() -> AsyncIterator[str]:
                yield _line({"type": "progress", "stage": "transcribe", "done_s": 1.5,
                             "total_s": total})  # fmt: skip
                await asyncio.to_thread(self.hold.wait)
                if self.fail:
                    yield _line({"type": "error", "message": "boom"})
                    return
                yield _line({"type": "progress", "stage": "diarize", "done_s": 0.0,
                             "total_s": total})  # fmt: skip
                yield _line({"type": "result", "language": "en", "duration_s": total,
                             "segments": [] if self.empty else self.segments})  # fmt: skip

            return StreamingResponse(lines(), media_type="application/x-ndjson")

        @app.websocket("/v1/live")
        async def live(ws: WebSocket) -> None:
            await ws.accept()
            self.sessions += 1
            self.queries.append(dict(ws.query_params))
            self.auth.append(ws.headers.get("authorization"))
            frames = 0
            try:
                while True:
                    data = await ws.receive_bytes()
                    if not data:
                        break
                    self.received += len(data)
                    if self.fail:
                        await ws.send_json({"type": "error", "message": "boom"})
                        await ws.close(code=1011)
                        return
                    frames += 1
                    shown = self.segments[: frames if self.grow else 1]
                    await ws.send_json({"type": "update", "segments": shown, "buffer": "x"})
                await asyncio.to_thread(self.hold.wait)
                await ws.send_json({"type": "update", "segments": self.segments, "buffer": ""})
                await ws.send_json({"type": "done"})
                await ws.close()
            except WebSocketDisconnect:
                return

        return app


def _line(event: dict) -> str:
    return json.dumps(event) + "\n"


@contextlib.contextmanager
def run_fake_asr(fake: FakeASR) -> Iterator[str]:
    """Serve `fake` on a free local port in a thread; yields the http base URL."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(fake.app(), host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        threading.Event().wait(0.02)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(5)
