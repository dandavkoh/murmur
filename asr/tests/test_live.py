"""WS /v1/live with fake models: message sequence, flush at the end, language, abort, clustering."""

import asyncio
import gc
import json
import threading

import numpy as np
import pytest
import uvicorn
import websockets
from conftest import FakeModels, speech_wav
from fastapi.testclient import TestClient
from test_api import wait_ready

from app import live
from app.live import Speakers
from app.main import create_app


@pytest.fixture
def fake():
    return FakeModels()


@pytest.fixture
def client(fake):
    with TestClient(create_app(lambda settings: fake)) as c:
        wait_ready(c)
        yield c


def chunks(data: bytes, n: int) -> list[bytes]:
    size = -(-len(data) // n)
    return [data[i : i + size] for i in range(0, len(data), size)]


def until_done(ws) -> list[dict]:
    messages = []
    while (msg := ws.receive_json())["type"] == "update":
        messages.append(msg)
    assert msg == {"type": "done"}
    return messages


async def start_server(fake) -> tuple[uvicorn.Server, asyncio.Task, int]:
    server = uvicorn.Server(
        uvicorn.Config(create_app(lambda s: fake), host="127.0.0.1", port=0, log_level="warning")
    )
    serving = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.1)  # models load in a task
    return server, serving, server.servers[0].sockets[0].getsockname()[1]


# -- clustering --


def unit(*xs: float) -> np.ndarray:
    return np.array(xs, float)


def test_speakers_are_numbered_by_first_appearance():
    s = Speakers(4)
    labels = [s.assign(unit(*e), 3.0) for e in [(1, 0), (0, 1), (0.9, 0.1), (0.1, 0.9)]]
    assert labels == [0, 1, 0, 1]


def test_max_speakers_caps_new_speakers():
    s = Speakers(2)
    assert [s.assign(unit(*e), 3.0) for e in [(1, 0, 0), (0, 1, 0), (0, 0.2, 1)]] == [0, 1, 1]


def test_zero_max_speakers_means_no_cap():
    s = Speakers(0)
    assert [s.assign(e, 3.0) for e in np.eye(9)] == list(range(9))


def test_short_utterance_never_opens_a_speaker():
    s = Speakers(4)
    assert s.assign(unit(1, 0, 0), 3.0) == 0
    assert s.assign(unit(0, 1, 0), 0.5) == 0
    assert s.assign(unit(0, 0, 1), 1.0) == 1


def test_unusable_embedding_keeps_the_current_speaker():
    s = Speakers(4)
    s.assign(unit(1, 0), 3.0)
    s.assign(unit(0, 1), 3.0)
    assert s.assign(unit(np.nan, 0), 3.0) == 1
    assert s.assign(unit(0, 0), 3.0) == 1
    assert len(s.centroids) == 2


def test_threshold_separates_similar_from_different_voices():
    def second(cos: float) -> int:
        s = Speakers(4)
        s.assign(unit(1, 0), 3.0)
        return s.assign(unit(cos, np.sqrt(1 - cos**2)), 3.0)

    assert second(live.SPEAKER_THRESHOLD + 0.05) == 0
    assert second(live.SPEAKER_THRESHOLD - 0.05) == 1


# -- WebSocket --


def test_stream_gives_full_state_updates_then_done(client, fake):
    audio = speech_wav((0, 3), (None, 1), (1, 4), (None, 1), (0, 2), (None, 1))
    with client.websocket_connect("/v1/live") as ws:
        for chunk in chunks(audio, 4):  # header in the first chunk, like the PWA
            ws.send_bytes(chunk)
        ws.send_bytes(b"")
        updates = until_done(ws)
    final = updates[-1]
    assert final["buffer"] == ""
    assert [(s["speaker"], s["text"]) for s in final["segments"]] == [
        (0, "spk1 3s"),
        (1, "spk2 4s"),
        (0, "spk1 2s"),
    ]
    starts = [s["start_s"] for s in final["segments"]]
    assert starts == pytest.approx([0, 4, 9], abs=0.05)
    for earlier, later in zip(updates, updates[1:], strict=False):  # full state, never a delta
        assert later["segments"][: len(earlier["segments"])] == earlier["segments"]
    assert ("live", "de", True) in fake.calls  # language locked after the first utterance
    assert fake.contexts[0] == ""
    assert fake.contexts[-1] == "spk1 3s spk2 4s"  # the two segments before the last one


def test_open_utterance_is_sent_as_buffer_and_flushed_at_the_end(client):
    with client.websocket_connect("/v1/live") as ws:
        ws.send_bytes(speech_wav((None, 1), (2, 3)))  # still speaking: nothing final yet
        while (msg := ws.receive_json())["buffer"] != "spk3 3s":  # grows as ffmpeg decodes
            assert msg["segments"] == []
        assert msg["segments"] == []
        ws.send_bytes(b"")
        final = until_done(ws)[-1]
    assert final["buffer"] == ""
    assert [s["text"] for s in final["segments"]] == ["spk3 3s"]


def test_forced_language_is_used_for_every_call(client, fake):
    with client.websocket_connect("/v1/live?language=fr") as ws:
        ws.send_bytes(speech_wav((0, 2), (None, 1)))
        ws.send_bytes(b"")
        until_done(ws)
    assert {c[1] for c in fake.calls if c[0] == "live"} == {"fr"}


def test_unsure_language_is_detected_per_utterance_until_locked(client, fake, monkeypatch):
    monkeypatch.setattr(live, "LANGUAGE_LOCK_PROB", 1.0)  # fake detection (0.99) never locks
    with client.websocket_connect("/v1/live") as ws:
        ws.send_bytes(speech_wav((0, 2), (None, 1), (1, 2), (None, 1)))
        ws.send_bytes(b"")
        until_done(ws)
    assert {c[1] for c in fake.calls if c[0] == "live"} == {None}


def test_silence_only_gives_no_segments(client):
    with client.websocket_connect("/v1/live") as ws:
        ws.send_bytes(speech_wav((None, 5)))
        ws.send_bytes(b"")
        assert ws.receive_json() == {"type": "done"}


@pytest.mark.parametrize(
    ("url", "message"),
    [("/v1/live?language=xx", "unknown language: xx"), ("/v1/live", "DecodeError")],
)
def test_errors_are_reported_as_error_message(client, url, message):
    with client.websocket_connect(url) as ws:
        ws.send_bytes(b"this is not audio")
        ws.send_bytes(b"")
        msg = ws.receive_json()
    assert msg["type"] == "error"
    assert message in msg["message"]


def test_not_ready_is_an_error():
    release = threading.Event()
    with TestClient(create_app(lambda settings: release.wait(5) and FakeModels())) as c:
        with c.websocket_connect("/v1/live") as ws:
            assert ws.receive_json() == {"type": "error", "message": "models are still loading"}
        release.set()
        wait_ready(c)


def test_api_key_is_required(monkeypatch, fake):
    monkeypatch.setenv("ASR_API_KEY", "s3cret")
    from app.config import get_settings

    get_settings.cache_clear()
    with TestClient(create_app(lambda s: fake)) as c:
        with pytest.raises(Exception), c.websocket_connect("/v1/live"):  # noqa: B017
            pass
        ok = {"Authorization": "Bearer s3cret"}
        wait_ready(c, ok)
        with c.websocket_connect("/v1/live", headers=ok) as ws:
            ws.send_bytes(speech_wav((0, 2), (None, 1)))
            ws.send_bytes(b"")
            assert until_done(ws)[-1]["segments"]


async def test_abort_mid_stream_releases_ffmpeg_tasks_and_audio(monkeypatch):
    """Real server and socket: the client vanishes mid-stream, nothing may be left behind."""
    procs = []
    spawn = asyncio.create_subprocess_exec

    async def tracked(*args, **kwargs):
        procs.append(proc := await spawn(*args, **kwargs))
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", tracked)
    server, serving, port = await start_server(FakeModels(delay=0.05))
    try:
        baseline = len(asyncio.all_tasks())
        audio = speech_wav(*[(i % 2, 3) for i in range(20)])
        async with websockets.connect(f"ws://127.0.0.1:{port}/v1/live") as ws:
            for chunk in chunks(audio, 20)[:5]:
                await ws.send(chunk)
            assert json.loads(await ws.recv())["type"] == "update"
        # gone without the empty end message
        for _ in range(200):
            if procs[0].returncode is not None and len(asyncio.all_tasks()) <= baseline:
                break
            await asyncio.sleep(0.02)
        assert len(procs) == 1
        assert procs[0].returncode is not None  # ffmpeg killed and reaped
        assert len(asyncio.all_tasks()) <= baseline  # no feed/process task left
        await asyncio.sleep(0.2)  # a model call already running in its thread may finish
        gc.collect()
        assert not [o for o in gc.get_objects() if isinstance(o, live.Session)]  # audio freed
    finally:
        server.should_exit = True
        await serving


async def test_several_sessions_at_once():
    """Concurrent sessions are independent; model calls are serialised by the GPU gate."""
    server, serving, port = await start_server(FakeModels(delay=0.01))
    try:

        async def one(speaker: int) -> list[dict]:
            audio = speech_wav((speaker, 2), (None, 1), (speaker, 2), (None, 1))
            async with websockets.connect(f"ws://127.0.0.1:{port}/v1/live") as ws:
                for chunk in chunks(audio, 3):
                    await ws.send(chunk)
                await ws.send(b"")
                msgs = [json.loads(m) async for m in ws]
            assert msgs[-1] == {"type": "done"}
            return msgs[-2]["segments"]

        results = await asyncio.gather(*(one(k) for k in range(3)))
        for k, segments in enumerate(results):
            assert [s["text"] for s in segments] == [f"spk{k + 1} 2s"] * 2
            assert {s["speaker"] for s in segments} == {0}  # labels are per session
    finally:
        server.should_exit = True
        await serving
