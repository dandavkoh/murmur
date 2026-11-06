"""The real models: faster-whisper + pyannote. Needs the `gpu` dependency group (only the image).

Interface: see app/transcribe.py. Tests use tests/fakes.py instead.
"""

import logging
from collections.abc import Callable, Iterator

import numpy as np
import torch
from faster_whisper import WhisperModel
from faster_whisper.vad import VadOptions, get_speech_timestamps
from pyannote.audio import Pipeline

from app.config import Settings
from app.live import MAX_UTTERANCE_S, MIN_SILENCE_S
from app.segments import Turn, Word, even_words

log = logging.getLogger(__name__)

RATE = 16000
# Robust language detection: after VAD, on several 30-s windows instead of only the first one.
LANGUAGE_DETECTION_SEGMENTS = 4
LANGUAGE_DETECTION_THRESHOLD = 0.9
LIVE_VAD = VadOptions(
    min_silence_duration_ms=int(MIN_SILENCE_S * 1000), max_speech_duration_s=MAX_UTTERANCE_S
)
LIVE_BEAM = {True: 5, False: 1}  # final utterance / provisional buffer (latency first)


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

    # -- live (app/live.py) --

    def speech(self, audio: np.ndarray) -> list[tuple[int, int]]:
        """Speech regions as sample ranges (Silero VAD on the CPU)."""
        return [(t["start"], t["end"]) for t in get_speech_timestamps(audio, LIVE_VAD)]

    def transcribe_text(
        self, audio: np.ndarray, language: str | None, final: bool, context: str
    ) -> tuple[str, str, float]:
        """(text, language, probability) of one utterance; language None = detect; context =
        the text before it."""
        segments, info = self.whisper.transcribe(
            audio,
            language=language,
            task="transcribe",
            beam_size=LIVE_BEAM[final],
            initial_prompt=context or None,
            condition_on_previous_text=False,
        )
        text = "".join(s.text for s in segments).strip()
        return text, info.language, info.language_probability

    def embed(self, audio: np.ndarray) -> np.ndarray:
        """Speaker embedding of one utterance, with the embedding model of the diarization
        pipeline (private attribute of pyannote 4's SpeakerDiarization; no second model)."""
        waveform = torch.from_numpy(audio)[None, None]
        return self.pipeline._embedding(waveform)[0]
