"""Check a deployed murmur-asr: post files to /v1/transcribe, save and score the results.

    python eval.py --url http://mai.manner.local:9022 [--runs 2] [--tag asr] out/de8.ogg ...

Writes <file>.<tag>.r<n>.hyp.json next to each file and prints one JSON line per run: wall time,
server-side stages, and the score against <file>.truth.json when it exists. Stdlib only.
"""

import argparse
import json
import os
import time
import urllib.request
from pathlib import Path

from score import score


def transcribe(url: str, path: Path, key: str | None) -> tuple[dict, dict]:
    """Result event and seconds until each stage first showed up."""
    headers = {"Content-Type": "application/octet-stream"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    with path.open("rb") as f:
        req = urllib.request.Request(f"{url}/v1/transcribe", data=f, headers=headers)
        req.add_header("Content-Length", str(path.stat().st_size))
        t0 = time.monotonic()
        stages: dict[str, float] = {}
        with urllib.request.urlopen(req, timeout=3600) as r:
            for line in r:
                event = json.loads(line)
                if event["type"] == "progress":
                    stages.setdefault(event["stage"], round(time.monotonic() - t0, 1))
                elif event["type"] == "error":
                    raise RuntimeError(event["message"])
                else:
                    stages["done"] = round(time.monotonic() - t0, 1)
                    return event, stages
    raise RuntimeError("stream ended without result")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--url", default="http://mai.manner.local:9022")
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--tag", default="asr")
    args = ap.parse_args()
    for path in args.files:
        stem = path.name.split(".")[0]
        truth_path = path.with_name(f"{stem}.truth.json")
        truth = json.loads(truth_path.read_text("utf-8")) if truth_path.exists() else None
        for n in range(1, args.runs + 1):
            result, stages = transcribe(args.url, path, os.environ.get("ASR_API_KEY"))
            hyp = path.with_name(f"{stem}.{args.tag}.r{n}.hyp.json")
            hyp.write_text(json.dumps(result, ensure_ascii=False, indent=1), "utf-8")
            row = {"file": path.name, "run": n, "duration_s": result["duration_s"], **stages}
            row["speakers_found"] = len({s["speaker"] for s in result["segments"]})
            if truth:
                row |= score(truth, result)
            else:
                row["language"] = result["language"]
            print(json.dumps(row, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
