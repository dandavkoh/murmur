"""The job runner without HTTP: queueing, cancellation, fallbacks, errors."""

import asyncio

import numpy as np
from conftest import RATE, FakeModels

from app import transcribe


def audio(seconds: float) -> np.ndarray:
    return np.zeros(int(seconds * RATE), np.float32)


async def collect(gen) -> list[dict]:
    return [e async for e in gen]


async def test_waiting_job_reports_queued_then_runs():
    fake = FakeModels()
    async with transcribe.GPU_LOCK:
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
        if not transcribe.GPU_LOCK.locked():
            break
        await asyncio.sleep(0.01)
    assert not transcribe.GPU_LOCK.locked()
    assert ("diarize", 4) not in fake.calls


async def test_cancelled_while_queued_never_touches_the_models():
    fake = FakeModels()
    async with transcribe.GPU_LOCK:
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
    assert not transcribe.GPU_LOCK.locked()


async def test_heartbeat_repeats_last_progress(monkeypatch):
    monkeypatch.setattr(transcribe, "HEARTBEAT_S", 0.01)
    fake = FakeModels(delay=0.05)
    events = await collect(transcribe.run(fake, audio(2), "de", 4))
    progress = [e for e in events if e["type"] == "progress"]
    assert len(progress) > 2  # 2 segments + diarize start + repeats
    assert events[-1]["type"] == "result"
