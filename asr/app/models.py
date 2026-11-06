"""The real models: faster-whisper + pyannote. Needs the `gpu` dependency group (only the image).

Interface: see app/transcribe.py. Tests use tests/fakes.py instead.
"""

import logging
from collections.abc import Callable, Iterator

import numpy as np
import torch
from faster_whisper import WhisperModel
from pyannote.audio import Pipeline

from app.config import Settings
from app.segments import Turn, Word, even_words

log = logging.getLogger(__name__)

RATE = 16000
# Robust language detection: after VAD, on several 30-s windows instead of only the first one.
LANGUAGE_DETECTION_SEGMENTS = 4
LANGUAGE_DETECTION_THRESHOLD = 0.9


class Models:
    def __init__(self, settings: Settings):
        token = settings.hf_token.get_secret_value() if settings.hf_token else None
        self.whisper = WhisperModel(
            settings.asr_model,
            device=settings.asr_device,
            compute_type=settings.asr_compute_type,
            download_root=str(settings.asr_models_dir / "whisper"),
        )
        pipeline = Pipeline.from_pretrained(
            settings.asr_diarization_model,
            revision=settings.asr_diarization_revision,
            token=token,
            cache_dir=settings.asr_models_dir / "hf",
        )
        if pipeline is None:
            raise RuntimeError(f"cannot load {settings.asr_diarization_model} (token, gated?)")
        self.pipeline = pipeline.to(torch.device(settings.asr_device))
        self.languages = frozenset(self.whisper.supported_languages)

    def detect_language(self, audio: np.ndarray) -> tuple[str, float]:
        language, prob, _ = self.whisper.detect_language(
            audio,
            vad_filter=True,
            language_detection_segments=LANGUAGE_DETECTION_SEGMENTS,
            language_detection_threshold=LANGUAGE_DETECTION_THRESHOLD,
        )
        return language, prob

    def transcribe(
        self, audio: np.ndarray, language: str, word_timestamps: bool
    ) -> Iterator[list[Word]]:
        segments, _ = self.whisper.transcribe(
            audio,
            language=language,
            task="transcribe",  # never translate
            word_timestamps=word_timestamps,
            vad_filter=True,  # Silero defaults: tuned values were worse or crashed (asr01)
            condition_on_previous_text=False,  # True swallowed whole turns in asr01 (fr2)
        )
        for s in segments:
            if word_timestamps:
                yield [Word(w.start, w.end, w.word) for w in s.words or []]
            else:
                yield even_words(s.start, s.end, s.text)

    def diarize(self, audio: np.ndarray, max_speakers: int, check: Callable[[], None]) -> list:
        kwargs = {"max_speakers": max_speakers} if max_speakers else {}
        waveform = torch.from_numpy(audio).unsqueeze(0)
        try:
            out = self.pipeline(
                {"waveform": waveform, "sample_rate": RATE},
                hook=lambda *args, **kw: check(),
                **kwargs,
            )
        finally:
            torch.cuda.empty_cache()  # give the GPU back to the other services between jobs
        return [
            Turn(s.start, s.end, speaker)
            for s, _, speaker in out.exclusive_speaker_diarization.itertracks(yield_label=True)
        ]
