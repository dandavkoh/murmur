"""Minimal fake WhisperLiveKit server (WS /asr + POST /v1/audio/transcriptions) for tests.

Mirrors the wire format verified in the backend05 spike (docs/architecture.md §14): the server
sends `config`, then full-snapshot `{"lines": [...]}` messages, and `{"type": "ready_to_stop"}`
after the client sent an empty binary frame. Speaker ids are ints starting at 1 (-2 = silence).
"""

import asyncio
import contextlib
import socket
import threading
from collections.abc import Iterator

import uvicorn
from fastapi import FastAPI, File, Form, UploadFile, WebSocket, WebSocketDisconnect

LINES = [
    {"speaker": 1, "text": " Good morning everyone.", "start": "0:00:00.20", "end": "0:00:02.00"},
    {"speaker": -2, "text": "", "start": "0:00:02.00", "end": "0:00:02.50"},
    {"speaker": 2, "text": " Thank you, I agree.", "start": "0:00:02.50", "end": "0:00:04.00"},
    {"speaker": 1, "text": " Then it is decided.", "start": "0:00:04.00", "end": "0:00:05.30"},
]


class FakeWLK:
    """Behaviour switches the tests flip; `received` records what the WS got."""

    def __init__(self) -> None:
        self.lines = LINES
        self.received = 0  # bytes received over /asr
        self.sessions = 0
        self.hold = threading.Event()  # tests clear it to keep a session open (kill tests)
        self.hold.set()
        self.empty_sessions = 0  # the first N sessions end without any line (flaky WLK)
        self.grow = False  # frame n answers with the first n lines (live preview updates)
        self.fail = False  # answer the first audio frame with an error and close
        self.queries: list[dict[str, str]] = []

    def app(self) -> FastAPI:
        app = FastAPI()

        @app.get("/health")
        async def health() -> dict:
            return {"status": "ok", "ready": True}

        @app.websocket("/asr")
        async def asr(ws: WebSocket) -> None:
            await ws.accept()
            self.sessions += 1
            self.queries.append(dict(ws.query_params))
            await ws.send_json({"type": "config", "useAudioWorklet": False, "mode": "full"})
            frames = 0
            try:
                while True:
                    data = await ws.receive_bytes()
                    if not data:
                        break
                    self.received += len(data)
                    if self.fail:
                        await ws.send_json({"type": "error", "error": "boom"})
                        await ws.close(code=1011)
                        return
                    frames += 1
                    first = (
                        []
                        if self.sessions <= self.empty_sessions
                        else self.lines[: frames if self.grow else 1]
                    )
                    await ws.send_json({"lines": first, "buffer_transcription": "x"})
                await asyncio.to_thread(self.hold.wait)
                lines = [] if self.sessions <= self.empty_sessions else self.lines
                await ws.send_json({"lines": lines, "buffer_transcription": ""})
                await ws.send_json({"type": "ready_to_stop"})
                await ws.close(code=1000)
            except WebSocketDisconnect:
                return

        @app.post("/v1/audio/transcriptions")
        async def batch(
            file: UploadFile = File(...),  # noqa: B008
            response_format: str = Form("json"),
        ) -> dict:
            await file.read()
            names: dict[int, str] = {}
            segments = []
            for line in self.lines:
                if line["speaker"] == -2 or not line["text"]:
                    continue
                label = names.setdefault(line["speaker"], chr(ord("A") + len(names)))
                segments.append(
                    {"start": _secs(line["start"]), "end": _secs(line["end"]),
                     "text": line["text"], "speaker": label}
                )  # fmt: skip
            return {"task": "transcribe", "segments": segments}

        return app


def _secs(ts: str) -> float:
    h, m, s = ts.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


@contextlib.contextmanager
def run_fake_wlk(fake: FakeWLK) -> Iterator[str]:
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
