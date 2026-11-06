import io
import tempfile
import threading
import time
import wave

import numpy as np
import pytest

from app import live
from app.config import get_settings
from app.segments import Turn, Word

RATE = 16000
FRAME = 160  # 10 ms
SPEECH_LEVEL = 0.05


def peak(audio) -> int:
    return round(float(np.abs(audio).max()) * 10)


def speech_wav(*parts: tuple[int | None, float]) -> bytes:
    """(speaker, seconds) parts, None = silence: speaker k is a tone with peak 0.1 * (k + 1)."""
    t = np.arange(int(sum(s for _, s in parts) * RATE)) / RATE
    tone = np.sin(2 * np.pi * 200 * t)
    pcm, pos = np.zeros(len(t), np.float32), 0
    for speaker, seconds in parts:
        n = int(seconds * RATE)
        if speaker is not None:
            pcm[pos : pos + n] = 0.1 * (speaker + 1) * tone[pos : pos + n]
        pos += n
    return wav_bytes(pcm=(pcm * 32767).astype(np.int16))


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
        self.contexts: list[str] = []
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

    # live: "speech" is |x| > SPEECH_LEVEL; the peak level identifies the speaker (see speech_wav)

    def speech(self, audio):
        frames = np.abs(audio[: len(audio) // FRAME * FRAME]).reshape(-1, FRAME).max(axis=1)
        regions: list[list[int]] = []
        for i in np.flatnonzero(frames > SPEECH_LEVEL):
            if regions and i * FRAME - regions[-1][1] < live.MIN_SILENCE_S * RATE:
                regions[-1][1] = (i + 1) * FRAME
            else:
                regions.append([i * FRAME, (i + 1) * FRAME])
        return [tuple(r) for r in regions]

    def transcribe_text(self, audio, language, final, context):
        self.calls.append(("live", language, final))
        self.contexts.append(context)
        time.sleep(self.delay)
        text = f"spk{peak(audio)} {len(audio) / RATE:.0f}s"
        return text, language or self.language, 1.0 if language else 0.99

    def embed(self, audio):
        e = np.zeros(10)
        e[peak(audio)] = 1.0
        return e

    def diarize(self, audio, max_speakers, check):
        self.calls.append(("diarize", max_speakers))
        check()
        if self.diarize_error:
            raise self.diarize_error
        half = len(audio) / RATE / 2
        return [Turn(0.0, half, "spk_b"), Turn(half, 2 * half, "spk_a")]


def wav_bytes(seconds: float = 0, pcm=None) -> bytes:
    rng = np.random.default_rng(0)
    samples = rng.normal(0, 300, int(seconds * RATE)).astype(np.int16) if pcm is None else pcm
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
