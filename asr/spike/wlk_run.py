"""asr01 spike: the same files through WLK (mai:9020) with Murmur's own client, read-only.

    cd backend && uv run python ../asr/spike/wlk_run.py ../asr/testdata/out/de6.ogg ...

Uses app.wlk.transcribe (4x realtime feed, exactly what Murmur gets today). Samples whole-card GPU
memory and the WLK container's RAM on mai over ssh while each file runs.
"""

import asyncio
import json
import re
import subprocess
import sys
import threading
import time
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "asr" / "testdata")]
from app import wlk  # noqa: E402
from score import score  # noqa: E402

SAMPLER = (
    "while :; do echo $(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits)"
    " $(docker stats --no-stream --format '{{.MemUsage}}' whisperlivekit | cut -d/ -f1); done"
)
TIMEOUT_S = (
    3600  # 2-h file at 4x realtime + drain; the client hung > 40 min after WLK closed a session
)
UNITS = {"KiB": 1 / 1024, "MiB": 1, "GiB": 1024}


class Sampler(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.proc = subprocess.Popen(
            ["ssh", "root@mai.manner.local", SAMPLER], stdout=subprocess.PIPE, text=True
        )
        self.gpu = self.ram = 0

    def run(self):
        for line in self.proc.stdout:
            m = re.match(r"(\d+) ([\d.]+)(\w+)", line.strip())
            if m:
                self.gpu = max(self.gpu, int(m[1]))
                self.ram = max(self.ram, int(float(m[2]) * UNITS.get(m[3], 1)))

    def stop(self):
        self.proc.kill()


async def _noop(_done: float, _fed: float) -> None:
    pass


def main() -> None:
    for path in map(Path, sys.argv[1:]):
        s = Sampler()
        s.start()
        t = time.time()
        try:
            tr = asyncio.run(asyncio.wait_for(wlk.transcribe([path], _noop), TIMEOUT_S))
        except Exception as exc:  # report and go on with the next file
            s.stop()
            print(json.dumps({"file": path.name, "model": "wlk", "error": repr(exc)[:300],
                              "wall_s": round(time.time() - t, 1), "gpu_peak_mb": s.gpu}), flush=True)  # fmt: skip
            continue
        elapsed = time.time() - t
        s.stop()
        hyp = {"language": tr.language, "segments": [asdict(x) for x in tr.segments]}
        path.with_suffix(".wlk.hyp.json").write_text(
            json.dumps(hyp, ensure_ascii=False, indent=1), "utf-8"
        )
        row = {"file": path.name, "model": "wlk", "duration_s": round(tr.duration_s, 1),
               "wall_s": round(elapsed, 1), "gpu_peak_mb": s.gpu, "wlk_ram_peak_mb": s.ram}  # fmt: skip
        truth = path.with_suffix(".truth.json")
        if truth.exists():
            row |= score(json.loads(truth.read_text("utf-8")), hyp)
        print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
