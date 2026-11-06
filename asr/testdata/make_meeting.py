"""Synthetic meeting generator: dialog pool -> multi-speaker audio + truth.json.

Voices come from local Piper TTS models (downloaded once into --voices), no cloud TTS.
Realism: per-speaker loudness and speech rate, pauses, short overlaps, interjections ("ja",
"genau") over other speakers, one speaker who returns after a long absence, room echo and pink
noise (ffmpeg). Truth times refer to the dry signal; echo and resampling do not shift them.

    python make_meeting.py --lang de --speakers 6 --out out/de6.ogg
    python make_meeting.py --suite out/          # all standard asr01 scenarios

ponytail: synthetic voices are cleaner and steadier than people in a room; proves function and
order of magnitude only. Real meetings are checked in the asr05 parallel run.
"""

import argparse
import json
import random
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np

DIALOGS = Path(__file__).parent / "dialogs"
RATE = 22050  # all voices below are Piper "medium" models
OUT_RATE = 16000
# (piper voice, speaker id or None), picked by asr/spike/voices.py: farthest-point selection on
# speaker embeddings, max pairwise cosine similarity de 0.38 / en 0.39 / fr 0.35. Arbitrary IDs of
# the multi-speaker models are often near-identical voices (a 2-speaker file came out as 1 speaker).
VOICES = {
    "de": [("de_DE-thorsten-medium", None)]
    + [("de_DE-mls-medium", s) for s in (12, 18, 150, 180, 24, 0, 186)],
    "en": [("en_US-libritts_r-medium", s) for s in (0, 380, 360, 240, 460, 260, 480, 680)],
    "fr": [("fr_FR-siwis-medium", None), ("fr_FR-mls-medium", 60), ("fr_FR-upmc-medium", 1)]
    + [("fr_FR-mls-medium", s) for s in (6, 30, 0, 48)]
    + [("fr_FR-upmc-medium", 0)],
}
SUITE = (
    [(f"{lang}{n}", lang, n, 0.0, 0.0) for lang in ("de", "en", "fr") for n in (2, 4, 6, 8)]
    + [(f"{lang}4_silence", lang, 4, 20.0, 0.0) for lang in ("de", "en", "fr")]
    + [("de6_long", "de", 6, 0.0, 120.0)]
)


def load_pool(lang: str) -> tuple[list[str], list[str]]:
    lines = [ln.strip() for ln in (DIALOGS / f"{lang}.txt").read_text("utf-8").splitlines()]
    lines = [ln for ln in lines if ln and not ln.startswith("#")]
    return [ln for ln in lines if not ln.startswith("~")], [ln[1:] for ln in lines if ln[0] == "~"]


class Tts:
    def __init__(self, voices_dir: Path):
        self.dir = voices_dir
        self.models: dict = {}
        self.cache: dict = {}

    def __call__(self, voice: str, sid: int | None, rate: float, text: str) -> np.ndarray:
        key = (voice, sid, rate, text)
        if key not in self.cache:
            from piper import PiperVoice, SynthesisConfig
            from piper.download_voices import download_voice

            if voice not in self.models:
                self.dir.mkdir(parents=True, exist_ok=True)
                if not (self.dir / f"{voice}.onnx").exists():
                    download_voice(voice, self.dir)
                self.models[voice] = PiperVoice.load(self.dir / f"{voice}.onnx")
            model = self.models[voice]
            assert model.config.sample_rate == RATE, f"{voice}: {model.config.sample_rate} Hz"
            cfg = SynthesisConfig(speaker_id=sid, length_scale=rate)
            chunks = [c.audio_float_array for c in model.synthesize(text, syn_config=cfg)]
            self.cache[key] = np.concatenate(chunks).astype(np.float32)
        return self.cache[key]


def plan(lang: str, n: int, minutes: float, rng: random.Random) -> list[tuple[int, str]]:
    """(speaker index, text) per contribution; nobody speaks twice in a row."""
    pool, _ = load_pool(lang)
    target = max(1, round(minutes * 60 / 6)) if minutes else len(pool)  # ~6 s per line
    lines = []
    while len(lines) < target:
        lines += rng.sample(pool, len(pool)) if minutes else pool
    lines = lines[:target]
    returner = n - 1 if n >= 4 else None  # absent in the middle half, then back
    order, prev = [], None
    for i, text in enumerate(lines):
        absent = returner is not None and 0.25 <= i / len(lines) < 0.75
        if i < n:
            spk = i  # everybody introduced early
        else:
            choices = [s for s in range(n) if s != prev and not (absent and s == returner)]
            spk = rng.choice(choices)
        order.append((spk, text))
        prev = spk
    return order


def build(lang: str, n: int, lead_s: float, minutes: float, seed: int, tts: Tts) -> tuple:
    rng = random.Random(seed)
    voices = VOICES[lang][:n]
    if n > len(voices):
        raise SystemExit(f"{lang}: only {len(voices)} voices")
    gain = [10 ** (rng.uniform(-9, 0) / 20) for _ in voices]
    speed = [rng.uniform(0.9, 1.15) for _ in voices]
    _, interjections = load_pool(lang)
    clips, turns = [], []
    prev_start = prev_end = lead_s
    for spk, text in plan(lang, n, minutes, rng):
        audio = tts(*voices[spk], speed[spk], text)
        r = rng.random()
        if r < 0.15 and turns:
            start = max(prev_start + 0.5, prev_end - rng.uniform(0.3, 0.8))  # overlap
        elif r < 0.20:
            start = prev_end + rng.uniform(4, 8)  # long pause
        else:
            start = prev_end + rng.uniform(0.3, 1.5)
        end = start + len(audio) / RATE
        clips.append((start, audio * gain[spk]))
        turns.append({"speaker": spk, "start_s": start, "end_s": end, "text": text})
        if n > 1 and rng.random() < 0.25 and end - start > 3:  # interjection over this turn
            other = rng.choice([s for s in range(n) if s != spk])
            word = rng.choice(interjections)
            ia = tts(*voices[other], speed[other], word)
            istart = start + rng.uniform(1, end - start - 1)
            clips.append((istart, ia * gain[other]))
            turns.append(
                {"speaker": other, "start_s": istart, "end_s": istart + len(ia) / RATE,
                 "text": word, "interjection": True}
            )  # fmt: skip
        prev_start, prev_end = start, max(end, prev_end)
    total = int((prev_end + 2.0) * RATE)
    mix = np.zeros(total, np.float32)
    for start, audio in clips:
        i = int(start * RATE)
        mix[i : i + len(audio)] += audio[: total - i]
    mix /= max(1.0, float(np.abs(mix).max()) / 0.9)
    turns.sort(key=lambda x: x["start_s"])
    for x in turns:
        x["speaker"] = f"S{x['speaker'] + 1}"
        x["start_s"], x["end_s"] = round(x["start_s"], 3), round(x["end_s"], 3)
    truth = {
        "language": lang, "speakers": n, "duration_s": round(total / RATE, 3),
        "lead_silence_s": lead_s, "seed": seed,
        "voices": [f"{v}#{s}" if s is not None else v for v, s in voices], "turns": turns,
    }  # fmt: skip
    return mix, truth


def write(mix: np.ndarray, truth: dict, out: Path, echo: bool, noise: float) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "dry.wav"
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(RATE)
            w.writeframes((mix * 32767).astype("<i2").tobytes())
        room = "aecho=0.8:0.7:23|47|71:0.25|0.15|0.08," if echo else ""
        graph = (
            f"[0:a]{room}aresample={OUT_RATE}[s];"
            f"anoisesrc=c=pink:r={OUT_RATE}:a={noise}[n];"
            "[s][n]amix=inputs=2:duration=first:normalize=0[o]"
        )
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(wav), "-filter_complex", graph,
             "-map", "[o]", "-ac", "1", "-c:a", "libopus", "-b:a", "32k", str(out)],
            check=True,
        )  # fmt: skip
    out.with_suffix(".truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--lang", choices=sorted(VOICES))
    ap.add_argument("--speakers", type=int, default=4)
    ap.add_argument("--lead-silence", type=float, default=0.0, help="seconds of noise first")
    ap.add_argument("--minutes", type=float, default=0.0, help="0 = one pass over the pool")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--no-echo", action="store_true")
    ap.add_argument("--noise", type=float, default=0.004, help="pink noise amplitude")
    ap.add_argument("--voices", type=Path, default=Path("/models/piper"))
    ap.add_argument("--out", type=Path, help="output .ogg (truth next to it)")
    ap.add_argument("--suite", type=Path, help="generate all asr01 scenarios into this dir")
    args = ap.parse_args()
    tts = Tts(args.voices)
    jobs = (
        [(args.suite / f"{name}.ogg", lang, n, lead, mins) for name, lang, n, lead, mins in SUITE]
        if args.suite
        else [(args.out, args.lang, args.speakers, args.lead_silence, args.minutes)]
    )
    for out, lang, n, lead, mins in jobs:
        mix, truth = build(lang, n, lead, mins, args.seed, tts)
        write(mix, truth, out, not args.no_echo, args.noise)
        print(f"{out}: {truth['duration_s'] / 60:.1f} min, {len(truth['turns'])} turns", flush=True)


if __name__ == "__main__":
    main()
