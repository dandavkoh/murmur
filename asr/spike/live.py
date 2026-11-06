"""asr01 spike: live feasibility on files (VAD utterances, Whisper, embedding, online clustering).

    python spike/live.py [--max-speakers 8] testdata/out/de6.ogg ...

Simulates the planned WS /v1/live path utterance by utterance (not in realtime) and reports
latency per utterance, live language lock and live-label accuracy for several thresholds.
"""

import argparse
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
import torch
from faster_whisper import WhisperModel
from faster_whisper.vad import VadOptions, get_speech_timestamps
from pyannote.audio import Inference, Model

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "testdata"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from run import RATE, decode  # noqa: E402
from score import best_mapping, truth_speaker  # noqa: E402

MAX_UTTERANCE_S = 15
MIN_NEW_SPEAKER_S = 1.0  # shorter utterances never open a new speaker (embedding unreliable)
LANG_LOCK_PROB = 0.8
THRESHOLDS = (0.2, 0.3, 0.4, 0.5, 0.6)


def cluster(embs: list[np.ndarray], durs: list[float], thr: float, max_spk: int) -> list[int]:
    cents: list[np.ndarray] = []
    labels = []
    for e, d in zip(embs, durs):
        sims = [float(c @ e / np.linalg.norm(c)) for c in cents]
        best = int(np.argmax(sims)) if sims else -1
        if best < 0 or (sims[best] < thr and len(cents) < max_spk and d >= MIN_NEW_SPEAKER_S):
            cents.append(e.copy())
            labels.append(len(cents) - 1)
        else:
            cents[best] += e
            labels.append(best)
    return labels


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--model", default="medium")
    ap.add_argument("--max-speakers", type=int, default=8)
    args = ap.parse_args()
    model = WhisperModel(
        args.model, device="cuda", compute_type="float16", download_root="/models/whisper"
    )
    emb_model = Model.from_pretrained(
        "pyannote/wespeaker-voxceleb-resnet34-LM", token=os.environ["HF_TOKEN"]
    )
    embed = Inference(emb_model, window="whole", device=torch.device("cuda"))
    for path in args.files:
        audio = decode(path)
        truth = json.loads(path.with_suffix(".truth.json").read_text("utf-8"))
        vad = VadOptions(min_silence_duration_ms=500, max_speech_duration_s=MAX_UTTERANCE_S)
        utts = get_speech_timestamps(audio, vad)
        lang, lock_at, embs, durs, lat = None, None, [], [], []
        for i, u in enumerate(utts):
            chunk = audio[u["start"] : u["end"]]
            t = time.time()
            if lang is None:
                cand, prob, _ = model.detect_language(chunk)
                if prob >= LANG_LOCK_PROB:
                    lang, lock_at = cand, i
            segs, _ = model.transcribe(chunk, language=lang or cand, task="transcribe", beam_size=1)
            _ = " ".join(s.text for s in segs)
            e = embed({"waveform": torch.from_numpy(chunk).unsqueeze(0), "sample_rate": RATE})
            lat.append(time.time() - t)
            embs.append(e / np.linalg.norm(e))
            durs.append(len(chunk) / RATE)
        mids = [(u["start"] + u["end"]) / 2 / RATE for u in utts]
        ref = [truth_speaker(truth["turns"], m) for m in mids]
        rows = {}
        for thr in THRESHOLDS:
            labels = cluster(embs, durs, thr, args.max_speakers)
            pairs = Counter((h, r) for h, r in zip(labels, ref) if r is not None)
            m = best_mapping(pairs)
            acc = sum(c for (h, r), c in pairs.items() if m.get(h) == r) / max(
                sum(pairs.values()), 1
            )
            rows[thr] = {"speakers": len(set(labels)), "acc": round(acc, 3)}
        print(json.dumps({
            "file": path.name, "truth_speakers": truth["speakers"], "utterances": len(utts),
            "utt_s_mean": round(float(np.mean(durs)), 1),
            "latency_ms_mean": round(1000 * float(np.mean(lat))), "latency_ms_p95": round(1000 * float(np.percentile(lat, 95))),
            "lang": f"{truth['language']}/{lang}", "lang_lock_utt": lock_at, "by_threshold": rows,
        }), flush=True)  # fmt: skip


if __name__ == "__main__":
    main()
