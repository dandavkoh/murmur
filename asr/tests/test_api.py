"""HTTP API with fake models: NDJSON format, language, auth, temp files, disconnect."""

import asyncio
import json
import threading

import httpx
import pytest
import uvicorn
from conftest import FakeModels, wav_bytes
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def fake():
    return FakeModels()


@pytest.fixture
def client(fake):
    app = create_app(lambda settings: fake)
    with TestClient(app) as c:
        wait_ready(c)
        yield c


def wait_ready(c: TestClient, headers: dict | None = None) -> None:
    for _ in range(500):
        if c.get("/health", headers=headers).json()["ready"]:
            return
        threading.Event().wait(0.01)
    raise AssertionError("models never became ready")


def ndjson(response) -> list[dict]:
    return [json.loads(line) for line in response.text.splitlines()]


def test_health_reports_ready_model_and_max_speakers(client):
    assert client.get("/health").json() == {
        "status": "ok",
        "ready": True,
        "model": "medium",
        "max_speakers": 4,
    }


def test_not_ready_while_models_load():
    release = threading.Event()
    app = create_app(lambda settings: release.wait(5) and FakeModels())
    with TestClient(app) as c:
        assert c.get("/health").json()["ready"] is False
        r = c.post("/v1/transcribe", content=wav_bytes(2))
        assert r.status_code == 503
        release.set()
        wait_ready(c)


def test_transcribe_streams_progress_then_result(client, fake, tmp_path):
    r = client.post("/v1/transcribe", content=wav_bytes(4))
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/x-ndjson"
    events = ndjson(r)
    *progress, result = events
    assert {e["type"] for e in progress} == {"progress"}
    assert [e["stage"] for e in progress] == ["transcribe"] * 4 + ["diarize"]
    assert all(e["total_s"] == 4.0 for e in progress)
    assert [e["done_s"] for e in progress[:4]] == [0.5, 1.5, 2.5, 3.5]
    assert result == {
        "type": "result",
        "language": "de",
        "duration_s": 4.0,
        "segments": [
            {"start_s": 0, "end_s": 1.5, "speaker": 0, "text": "w0. w1."},
            {"start_s": 2, "end_s": 3.5, "speaker": 1, "text": "w2. w3."},
        ],
    }
    assert ("detect",) in fake.calls
    assert list((tmp_path / "tmp").iterdir()) == []  # temp file deleted


def test_forced_language_skips_detection(client, fake):
    result = ndjson(client.post("/v1/transcribe?language=fr", content=wav_bytes(2)))[-1]
    assert result["language"] == "fr"
    assert ("detect",) not in fake.calls
    assert ("transcribe", "fr", True) in fake.calls


def test_unknown_language_is_rejected(client):
    assert client.post("/v1/transcribe?language=xx", content=wav_bytes(2)).status_code == 422


def test_undecodable_audio_is_400_and_temp_file_is_deleted(client, tmp_path):
    r = client.post("/v1/transcribe", content=b"this is not audio")
    assert r.status_code == 400
    assert "cannot decode" in r.json()["detail"]
    assert list((tmp_path / "tmp").iterdir()) == []


def test_empty_body_is_400(client):
    assert client.post("/v1/transcribe", content=b"").status_code == 400


def test_max_speakers_comes_from_config(monkeypatch, fake):
    monkeypatch.setenv("ASR_MAX_SPEAKERS", "8")
    from app.config import get_settings

    get_settings.cache_clear()
    with TestClient(create_app(lambda s: fake)) as c:
        wait_ready(c)
        assert c.get("/health").json()["max_speakers"] == 8
        c.post("/v1/transcribe", content=wav_bytes(2))
    assert ("diarize", 8) in fake.calls


def test_api_key_is_required_on_every_route(monkeypatch, fake):
    monkeypatch.setenv("ASR_API_KEY", "s3cret")
    from app.config import get_settings

    get_settings.cache_clear()
    with TestClient(create_app(lambda s: fake)) as c:
        assert c.get("/health").status_code == 401
        assert c.get("/health", headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert c.post("/v1/transcribe", content=wav_bytes(1)).status_code == 401
        ok = {"Authorization": "Bearer s3cret"}
        assert c.get("/health", headers=ok).status_code == 200
        wait_ready(c, ok)
        assert c.post("/v1/transcribe", content=wav_bytes(1), headers=ok).status_code == 200


async def test_client_disconnect_cancels_the_job():
    """Real server and socket: dropping the connection must stop the model work."""
    fake = FakeModels(delay=0.02)
    server = uvicorn.Server(
        uvicorn.Config(create_app(lambda s: fake), host="127.0.0.1", port=0, log_level="warning")
    )
    serving = asyncio.create_task(server.serve())
    try:
        while not server.started:
            await asyncio.sleep(0.01)
        port = server.servers[0].sockets[0].getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        async with httpx.AsyncClient(base_url=base) as c:
            while not (await c.get("/health")).json()["ready"]:
                await asyncio.sleep(0.01)
            async with c.stream("POST", "/v1/transcribe", content=wav_bytes(300)) as r:
                async for line in r.aiter_lines():
                    assert json.loads(line)["stage"] == "transcribe"
                    break
        assert await asyncio.to_thread(fake.stopped.wait, 5)
        assert fake.yielded < 150
        assert not any(c[0] == "diarize" for c in fake.calls)
    finally:
        server.should_exit = True
        await serving
