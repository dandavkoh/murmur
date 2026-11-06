import io
import tempfile
import threading
import time
import wave

import numpy as np
import pytest

from app.config import get_settings
from app.segments import Turn, Word

RATE = 16000


class FakeModels:
    """Same interface as app.models.Models: one segment with one word per second of audio,
    two speakers (first half / second half)."""

    languages = frozenset({"de", "en", "fr"})

    def __init__(self, language="de", delay=0.0, crash_after=None, diarize_error=None):
        self.language = language
        self.delay = delay
        self.crash_after = crash_after  # IndexError at this segment while word_timestamps=True
        self.diarize_error = diarize_error
        self.calls: list[tuple] = []
        self.yielded = 0
        self.stopped = threading.Event()  # set when a transcribe generator ends or is dropped

    def detect_language(self, audio):
        self.calls.append(("detect",))
        return self.language, 0.99

    def transcribe(self, audio, language, word_timestamps):
        self.calls.append(("transcribe", language, word_timestamps))
        try:
            for i in range(int(len(audio) / RATE)):
                time.sleep(self.delay)
                if word_timestamps and i == self.crash_after:
                    raise IndexError("list index out of range")
                self.yielded += 1
                yield [Word(i, i + 0.5, f" w{i}.")]
        finally:
            self.stopped.set()

    def diarize(self, audio, max_speakers, check):
        self.calls.append(("diarize", max_speakers))
        check()
        if self.diarize_error:
            raise self.diarize_error
        half = len(audio) / RATE / 2
        return [Turn(0.0, half, "spk_b"), Turn(half, 2 * half, "spk_a")]


def wav_bytes(seconds: float) -> bytes:
    samples = np.random.default_rng(0).normal(0, 300, int(seconds * RATE)).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(samples.tobytes())
    return buf.getvalue()


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    """Clean settings per test; temp files go to tmp_path/tmp so tests can see leftovers."""
    for name in ("ASR_API_KEY", "ASR_MAX_SPEAKERS", "ASR_MODEL"):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / "tmp").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "tmp"))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
