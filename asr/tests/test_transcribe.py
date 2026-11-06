"""The job runner without HTTP: queueing, cancellation, fallbacks, errors."""

import asyncio
import threading
import time

import numpy as np
from conftest import RATE, FakeModels

from app import transcribe


def audio(seconds: float) -> np.ndarray:
    return np.zeros(int(seconds * RATE), np.float32)


async def collect(gen) -> list[dict]:
    return [e async for e in gen]


async def test_waiting_job_reports_queued_then_runs():
    fake = FakeModels()
    async with transcribe.BATCH_LOCK:
        gen = transcribe.run(fake, audio(4), "de", 4)
        first = await anext(gen)
        await asyncio.sleep(0.05)
        assert fake.calls == []  # nothing touches the models while another job holds the GPU
    events = [first, *await collect(gen)]
    assert first == {"type": "progress", "stage": "queued", "done_s": 0.0, "total_s": 4.0}
    assert events[-1]["type"] == "result"


async def test_closing_the_stream_cancels_the_job_and_frees_the_gpu():
    fake = FakeModels(delay=0.02)
    gen = transcribe.run(fake, audio(200), "de", 4)
    assert (await anext(gen))["stage"] == "transcribe"
    await gen.aclose()
    assert await asyncio.to_thread(fake.stopped.wait, 2)
    assert fake.yielded < 50
    for _ in range(100):
        if not transcribe.BATCH_LOCK.locked():
            break
        await asyncio.sleep(0.01)
    assert not transcribe.BATCH_LOCK.locked()
    assert ("diarize", 4) not in fake.calls


async def test_cancelled_while_queued_never_touches_the_models():
    fake = FakeModels()
    async with transcribe.BATCH_LOCK:
        gen = transcribe.run(fake, audio(4), "de", 4)
        assert (await anext(gen))["stage"] == "queued"
        await gen.aclose()
    await asyncio.sleep(0.05)
    assert fake.calls == []


async def test_word_timestamp_crash_continues_without_duplicates():
    fake = FakeModels(crash_after=3)
    result = (await collect(transcribe.run(fake, audio(6), "de", 4)))[-1]
    text = " ".join(s["text"] for s in result["segments"])
    assert text.split() == [f"w{i}." for i in range(6)]
    assert [c for c in fake.calls if c[0] == "transcribe"] == [
        ("transcribe", "de", True),
        ("transcribe", "de", False),
    ]


async def test_model_error_becomes_an_error_line():
    fake = FakeModels(diarize_error=RuntimeError("CUDA out of memory"))
    events = await collect(transcribe.run(fake, audio(3), "de", 4))
    assert events[-1] == {"type": "error", "message": "RuntimeError: CUDA out of memory"}
    assert not transcribe.BATCH_LOCK.locked()


async def test_heartbeat_repeats_last_progress(monkeypatch):
    monkeypatch.setattr(transcribe, "HEARTBEAT_S", 0.01)
    fake = FakeModels(delay=0.05)
    events = await collect(transcribe.run(fake, audio(2), "de", 4))
    progress = [e for e in events if e["type"] == "progress"]
    assert len(progress) > 2  # 2 segments + diarize start + repeats
    assert events[-1]["type"] == "result"


def test_live_calls_go_before_the_rest_of_a_batch_job():
    gpu = transcribe.Gpu()
    log: list[str] = []
    batch_running = threading.Event()
    live_waiting = threading.Event()

    def batch() -> None:
        with gpu.use(live=False):
            batch_running.set()
            live_waiting.wait(2)
            time.sleep(0.05)  # the live call is queued by now
            for i in range(3):
                log.append(f"batch{i}")
                gpu.yield_to_live()

    def live() -> None:
        batch_running.wait(2)
        live_waiting.set()
        with gpu.use(live=True):
            log.append("live")

    threads = [threading.Thread(target=batch), threading.Thread(target=live)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    assert log == ["batch0", "live", "batch1", "batch2"]  # one batch step, then live


def test_waiting_live_call_goes_before_a_waiting_batch_job():
    gpu = transcribe.Gpu()
    log: list[str] = []
    with gpu.use(live=False):
        threads = [
            threading.Thread(target=lambda n=n, lv=lv: _use(gpu, lv, log, n))
            for n, lv in [("batch", False), ("live", True)]
        ]
        for t in threads:
            t.start()
            time.sleep(0.05)
    for t in threads:
        t.join(5)
    assert log == ["live", "batch"]


def _use(gpu, live: bool, log: list[str], name: str) -> None:
    with gpu.use(live=live):
        log.append(name)


def test_batch_stays_paused_for_a_whole_live_step():
    gpu = transcribe.Gpu()
    log: list[str] = []
    batch_running = threading.Event()
    step_started = threading.Event()

    def batch() -> None:
        with gpu.use(live=False):
            batch_running.set()
            step_started.wait(2)
            for i in range(3):
                log.append(f"batch{i}")
                gpu.yield_to_live()

    def live() -> None:
        batch_running.wait(2)
        with gpu.live_step():
            step_started.set()
            for i in range(2):
                time.sleep(0.05)  # CPU work between the model calls of one step
                with gpu.use(live=True):
                    log.append(f"live{i}")

    threads = [threading.Thread(target=batch), threading.Thread(target=live)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    assert log == ["batch0", "live0", "live1", "batch1", "batch2"]
