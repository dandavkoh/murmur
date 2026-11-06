"""asr01 spike: faster-whisper + pyannote offline on files; throwaway (deleted in asr02).

    python spike/run.py [--model medium] [--max-speakers 4,8,0] out/a.ogg out/b.ogg ...

Writes <file>.<model>.ms<k>.hyp.json (segment format of roadmap-asr) and prints one JSON line per
run with timings, GPU peak (whole card, nvidia-smi) and process RAM peak; scored when a
<file>.truth.json exists next to the audio.
"""

import argparse
import json
import os
import resource
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import torch
from faster_whisper import WhisperModel
from pyannote.audio import Pipeline

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "testdata"))
from score import score  # noqa: E402

RATE = 16000
PIPELINE = "pyannote/speaker-diarization-community-1"
PAUSE_S = 1.5
MAX_SEGMENT_S = 30.0
# Silero defaults kept: 0.3/800 ms lost on fr8 (WER +8 pts), 0.4/600 ms crashed faster-whisper on fr2
VAD = None


class GpuPeak(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.peak = self.now()
        self.running = True

    @staticmethod
    def now() -> int:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, check=True,
        )  # fmt: skip
        return int(out.stdout.split()[0])

    def run(self):
        while self.running:
            self.peak = max(self.peak, self.now())
            time.sleep(0.2)


def decode(path: Path) -> np.ndarray:
    raw = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(RATE),
         "-f", "f32le", "pipe:1"],
        capture_output=True, check=True,
    ).stdout  # fmt: skip
    return np.frombuffer(raw, np.float32).copy()


def detect_language(model: WhisperModel, audio: np.ndarray) -> dict:
    """Robust (VAD + several windows) vs naive (first 30 s, Whisper default)."""
    lang, prob, _ = model.detect_language(
        audio, vad_filter=True, language_detection_segments=4, language_detection_threshold=0.9
    )
    naive, nprob, _ = model.detect_language(audio[: 30 * RATE])
    return {"language": lang, "prob": round(prob, 3), "naive": naive, "naive_prob": round(nprob, 3)}


def assign(words: list, turns: list[tuple[float, float, str]]) -> list:
    """Speaker per word: largest overlap, else the nearest turn."""
    out = []
    for w in words:
        best = max(turns, key=lambda t: min(w.end, t[1]) - max(w.start, t[0]), default=None)
        if best is None:
            spk = None
        elif min(w.end, best[1]) - max(w.start, best[0]) > 0:
            spk = best[2]
        else:
            spk = min(turns, key=lambda t: min(abs(w.start - t[1]), abs(t[0] - w.end)))[2]
        out.append((w, spk))
    return out


def segments(words: list) -> list[dict]:
    ids: dict = {}
    segs: list[dict] = []
    for w, spk in words:
        sid = ids.setdefault(spk, len(ids))
        cur = segs[-1] if segs else None
        new = (
            cur is None or cur["speaker"] != sid or w.start - cur["end_s"] >= PAUSE_S
            or (cur["end_s"] - cur["start_s"] >= MAX_SEGMENT_S and cur["text"][-1:] in ".?!")
        )  # fmt: skip
        if new:
            segs.append(
                {
                    "start_s": round(w.start, 2),
                    "end_s": round(w.end, 2),
                    "speaker": sid,
                    "text": w.word.strip(),
                }
            )
        else:
            cur["end_s"] = round(w.end, 2)
            cur["text"] += w.word
    return segs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--model", default="medium")
    ap.add_argument("--max-speakers", default="4,8,0", help="comma list, 0 = automatic")
    ap.add_argument("--language", default="auto")
    ap.add_argument("--no-diarize", action="store_true", help="language/text check only")
    args = ap.parse_args()
    gpu = GpuPeak()
    base = gpu.peak
    gpu.start()
    t0 = time.time()
    model = WhisperModel(
        args.model, device="cuda", compute_type="float16", download_root="/models/whisper"
    )
    pipe = None
    if not args.no_diarize:
        pipe = Pipeline.from_pretrained(PIPELINE, token=os.environ["HF_TOKEN"]).to(
            torch.device("cuda")
        )
    print(json.dumps({"load_s": round(time.time() - t0, 1), "gpu_base_mb": base}), flush=True)
    for path in args.files:
        audio = decode(path)
        dur = len(audio) / RATE
        gpu.peak = GpuPeak.now()
        t = time.time()
        lang = (
            detect_language(model, audio)
            if args.language == "auto"
            else {"language": args.language}
        )
        segs, _ = model.transcribe(
            audio,
            language=lang["language"],
            task="transcribe",
            word_timestamps=True,
            vad_filter=True,
            condition_on_previous_text=False,  # True dropped 26 % of fr2 (whole turns skipped)
            vad_parameters=VAD,
        )
        words = [w for s in segs for w in s.words]
        t_asr = time.time() - t
        truth_path = path.with_suffix(".truth.json")
        truth = json.loads(truth_path.read_text("utf-8")) if truth_path.exists() else None
        for ms in [0] if args.no_diarize else [int(x) for x in args.max_speakers.split(",")]:
            t = time.time()
            if pipe is None:
                turns = [(0.0, dur, "x")]
            else:
                kw = {"max_speakers": ms} if ms else {}
                wav = torch.from_numpy(audio).unsqueeze(0)
                out = pipe({"waveform": wav, "sample_rate": RATE}, **kw)
                turns = [
                    (s.start, s.end, spk)
                    for s, _, spk in out.exclusive_speaker_diarization.itertracks(yield_label=True)
                ]
            t_dia = time.time() - t
            hyp = {"language": lang["language"], "segments": segments(assign(words, turns))}
            name = f"{path.with_suffix('')}.{args.model}.ms{ms}"
            Path(f"{name}.hyp.json").write_text(json.dumps(hyp, ensure_ascii=False, indent=1))
            row = {
                "file": path.name, "model": args.model, "max_speakers": ms or "auto",
                "duration_s": round(dur, 1), "asr_s": round(t_asr, 1), "diarize_s": round(t_dia, 1),
                "gpu_peak_mb": gpu.peak, "gpu_extra_mb": gpu.peak - base,
                "ram_peak_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024, **lang,
            }  # fmt: skip
            if truth:
                row |= score(truth, hyp)
            print(json.dumps(row), flush=True)
    gpu.running = False


if __name__ == "__main__":
    main()
