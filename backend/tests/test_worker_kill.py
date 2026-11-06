"""Kill the real server process in the middle of a transcription; after a restart it must finish.

Uses a real uvicorn subprocess (hard kill, no graceful shutdown) and the fake murmur-asr server.
"""

import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from fake_asr import FakeASR, run_fake_asr

BACKEND = Path(__file__).resolve().parents[1]
SAMPLE = BACKEND / "tests" / "fixtures" / "sample_speech.wav"
STARTUP_TIMEOUT_S = 30
PIPELINE_TIMEOUT_S = 60

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_until(predicate, timeout: float, what: str):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if result := predicate():
            return result
        time.sleep(0.2)
    raise AssertionError(f"timed out waiting for {what}")


def start_server(env: dict[str, str], port: int) -> subprocess.Popen:
    proc = subprocess.Popen(  # noqa: S603
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=BACKEND,
        env=env,
    )
    base = f"http://127.0.0.1:{port}"

    def up() -> bool:
        try:
            return httpx.get(f"{base}/api/health", timeout=1).status_code == 200
        except httpx.HTTPError:
            return False

    wait_until(up, STARTUP_TIMEOUT_S, "server start")
    return proc


def db_rows(db: Path, sql: str) -> list[tuple]:
    with sqlite3.connect(db) as conn:
        return conn.execute(sql).fetchall()


def test_kill_during_transcription_then_restart_completes(tmp_path):
    fake = FakeASR()
    fake.hold.clear()  # the service holds the job open: it hangs mid-transcription
    db = tmp_path / "murmur.db"
    port = free_port()
    base = f"http://127.0.0.1:{port}"

    with run_fake_asr(fake) as asr_url:
        env = {
            **os.environ,
            "SESSION_SECRET": "kill-test-secret-kill-test-secret-1234",
            "AUTH_MODE": "dev",
            "DEV_USERS": "alice:alice",
            "DATABASE_URL": f"sqlite:///{db}",
            "DATA_DIR": str(tmp_path / "data"),
            "ASR_BASE_URL": asr_url,
            "WORKER_ENABLED": "true",
            # Never reach the real LLM from a test: later pipeline steps fail fast instead.
            "LLM_API_BASE": "http://127.0.0.1:9/v1",
        }
        server = start_server(env, port)
        try:
            with httpx.Client(base_url=base, timeout=10) as api:
                api.post("/api/auth/login", json={"username": "alice", "password": "alice"})
                mid = api.post("/api/meetings", json={"source": "upload", "mime": "audio/wav"})
                mid = mid.json()["id"]
                api.put(f"/api/meetings/{mid}/parts/0/chunks/0", content=SAMPLE.read_bytes())
                api.post(f"/api/meetings/{mid}/finish").raise_for_status()

                wait_until(
                    lambda: fake.received > 0, PIPELINE_TIMEOUT_S, "audio reaching murmur-asr"
                )
                assert db_rows(db, "select status from job where kind='transcribe'") == [
                    ("running",)
                ]
        finally:
            server.kill()  # hard kill: no shutdown hooks run
            server.wait()

        fake.hold.set()  # the restarted job gets a normal answer
        server = start_server(env, port)
        try:
            # Only the transcription is under test; speakers/summary come after it.
            wait_until(
                lambda: (
                    db_rows(db, "select status from job where kind='transcribe'") == [("done",)]
                ),
                PIPELINE_TIMEOUT_S,
                "transcription to be done after restart",
            )
        finally:
            server.kill()
            server.wait()

    assert db_rows(db, "select count(*) from segment") == [(3,)]
    assert db_rows(db, "select status, attempts from job where kind='transcribe'") == [("done", 1)]
    assert fake.jobs == 2  # the killed run and the successful rerun
