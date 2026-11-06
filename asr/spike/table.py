"""asr01 spike: markdown table murmur-asr vs. WLK from saved *.hyp.json + *.truth.json.

python asr/spike/table.py asr/testdata/out
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "testdata"))
from score import score  # noqa: E402

RUNS = [
    ("WLK", "wlk"),
    ("asr ms4", "medium.ms4"),
    ("asr ms8", "medium.ms8"),
    ("asr auto", "medium.ms0"),
]
COLS = [
    "language",
    "speakers",
    "words",
    "coverage",
    "wer",
    "spk_acc",
    "change_recall",
    "ts_med_s",
    "ts_p90_s",
]


def main() -> None:
    out = Path(sys.argv[1])
    print(
        "| Datei | Lauf | Sprache | Sprecher | Wörter | Abdeckung | WER | Wort→Sprecher | Wechsel | ts med | ts p90 |"
    )
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for truth_path in sorted(out.glob("*.truth.json")):
        name = truth_path.name.removesuffix(".truth.json")
        truth = json.loads(truth_path.read_text("utf-8"))
        for label, suffix in RUNS:
            hyp_path = out / f"{name}.{suffix}.hyp.json"
            if hyp_path.exists():
                r = score(truth, json.loads(hyp_path.read_text("utf-8")))
                print(f"| {name} | {label} | " + " | ".join(str(r[c]) for c in COLS) + " |")


if __name__ == "__main__":
    main()
