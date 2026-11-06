"""Check live preview like the PWA does it: a file as 3-s WebM/Opus chunks in real time.

    uv run python testdata/live_eval.py [--url ws://mai.manner.local:9022] [--wlk] out/de4.ogg ...

The file is encoded once to one WebM/Opus stream (header in the first chunk) and cut into
chunk-sized pieces; piece i is sent when its audio would be recorded, i.e. at (i + 1) * chunk.
--wlk talks WhisperLiveKit's /asr protocol instead (default URL then ws://mai.manner.local:9020).

Per file one JSON line: text lag, seconds from the empty end message to done, update count, and
the score of the final segments against <file>.truth.json. The final state is written to
<file>.<tag>.hyp.json.

Text lag (needs truth.json, same for both protocols, no timestamps involved): every 0.5 s the
words shown so far are counted; lag = audio sent minus the time at which the truth had spoken that
many words. `lag_fixed` counts fixed segments only, `lag_seen` also the provisional buffer (what
the user sees). Median / p90 over the stream.
"""

import argparse
import asyncio
import json
import math
import os
import subprocess
import time
from pathlib import Path

import websockets
from score import score, words

SAMPLE_S = 0.5
SILENCE_SPEAKER = -2  # WLK's marker for a pause


def webm(path: Path) -> tuple[bytes, float]:
    """WebM/Opus 48 kHz mono like MediaRecorder, and the duration."""
    out = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "48000",
         "-c:a", "libopus", "-b:a", "32k", "-f", "webm", "pipe:1"],
        capture_output=True, check=True,
    ).stdout  # fmt: skip
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, check=True, text=True,
    ).stdout  # fmt: skip
    return out, float(probe)


def seconds(ts: str) -> float:
    h, m, s = ts.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def segments_of(msg: dict, wlk: bool) -> list[dict] | None:
    """Fixed segments of an update in murmur-asr's format, None if msg is no update."""
    if not wlk:
        return msg["segments"] if msg["type"] == "update" else None
    if "lines" not in msg:
        return None
    return [
        {"start_s": seconds(x["start"]), "end_s": seconds(x["end"]), "speaker": x["speaker"],
         "text": x["text"].strip(), "language": x.get("detected_language")}
        for x in msg["lines"]
        if x.get("speaker") != SILENCE_SPEAKER and (x.get("text") or "").strip()
    ]  # fmt: skip


def spoken_at(truth: dict) -> list[float]:
    """Time at which the n-th truth word has been spoken (words spread evenly per turn)."""
    times = []
    for t in truth["turns"]:
        ws = words(t["text"])
        step = (t["end_s"] - t["start_s"]) / max(len(ws), 1)
        times += [t["start_s"] + (i + 1) * step for i in range(len(ws))]
    return sorted(times)


def lag(sent: float, shown: int, spoken: list[float]) -> float:
    return max(0.0, sent - (spoken[min(shown, len(spoken)) - 1] if shown else 0.0))


def stats(xs: list[float]) -> tuple[float, float]:
    xs = sorted(xs) or [0.0]
    return round(xs[len(xs) // 2], 1), round(xs[int(len(xs) * 0.9)], 1)


async def run(url: str, path: Path, chunk_s: float, wlk: bool, spoken: list[float]) -> dict:
    data, duration = webm(path)
    n = math.ceil(duration / chunk_s)
    size = math.ceil(len(data) / n)
    state = {"segments": [], "buffer": "", "updates": 0, "done_at": None}
    fixed_lags: list[float] = []
    seen_lags: list[float] = []
    headers = {"Authorization": f"Bearer {k}"} if (k := os.environ.get("ASR_API_KEY")) else None
    async with websockets.connect(url, max_size=None, additional_headers=headers) as ws:
        t0 = time.monotonic()

        async def send() -> float:
            for i in range(n):
                await asyncio.sleep(max(0.0, t0 + (i + 1) * chunk_s - time.monotonic()))
                await ws.send(data[i * size : (i + 1) * size])
            await ws.send(b"")
            return time.monotonic()

        async def receive() -> None:
            async for raw in ws:
                msg = json.loads(raw)
                if msg.get("type") in ("done", "ready_to_stop"):
                    state["done_at"] = time.monotonic()
                    return
                if msg.get("type") == "error" or msg.get("status") == "error":
                    raise RuntimeError(msg)
                if (segs := segments_of(msg, wlk)) is not None:
                    state["segments"] = segs
                    state["buffer"] = msg.get("buffer_transcription" if wlk else "buffer") or ""
                    state["updates"] += 1

        async def sample() -> None:
            while True:
                await asyncio.sleep(SAMPLE_S)
                sent = min(time.monotonic() - t0, duration)
                fixed = sum(len(words(s["text"])) for s in state["segments"])
                fixed_lags.append(lag(sent, fixed, spoken))
                seen_lags.append(lag(sent, fixed + len(words(state["buffer"])), spoken))

        sampler = asyncio.create_task(sample())
        receiver = asyncio.create_task(receive())
        ended = await send()
        await asyncio.wait_for(receiver, 120)
        sampler.cancel()
    result = {
        "segments": state["segments"],
        "updates": state["updates"],
        "flush_s": round(state["done_at"] - ended, 1),
    }
    if spoken:
        result["lag_fixed_s"] = "{} / {}".format(*stats(fixed_lags))
        result["lag_seen_s"] = "{} / {}".format(*stats(seen_lags))
    return result


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--url")
    ap.add_argument("--wlk", action="store_true")
    ap.add_argument("--language", default="auto")
    ap.add_argument("--chunk", type=float, default=3.0)
    ap.add_argument("--tag")
    args = ap.parse_args()
    base = args.url or ("ws://mai.manner.local:9020" if args.wlk else "ws://mai.manner.local:9022")
    url = base + ("/asr" if args.wlk else "/v1/live")
    if args.language != "auto":
        url += f"?language={args.language}"
    tag = args.tag or ("wlk_live" if args.wlk else "live")
    for path in args.files:
        stem = path.name.split(".")[0]
        truth_path = path.with_name(f"{stem}.truth.json")
        truth = json.loads(truth_path.read_text("utf-8")) if truth_path.exists() else None
        spoken = spoken_at(truth) if truth else []
        result = asyncio.run(run(url, path, args.chunk, args.wlk, spoken))
        language = next((s.pop("language", None) for s in result["segments"]), None)
        for s in result["segments"]:
            s.pop("language", None)
        hyp = {"language": language or args.language, "segments": result.pop("segments")}
        path.with_name(f"{stem}.{tag}.hyp.json").write_text(
            json.dumps(hyp, ensure_ascii=False, indent=1), "utf-8"
        )
        row = {"file": path.name, "tag": tag, **result}
        if truth:
            row |= score(truth, hyp)
        print(json.dumps(row, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
