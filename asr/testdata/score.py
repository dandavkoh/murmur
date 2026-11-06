"""Score a transcript against truth.json (from make_meeting.py), no listening needed.

hyp.json: {"language": "de", "segments": [{"start_s", "end_s", "speaker", "text"}, ...]}
(speaker labels are opaque: ints, "A", ...).

    python score.py out/de6.truth.json out/de6.hyp.json     # prints one JSON line
    python score.py --selftest

Metrics: language, speakers (truth/hyp), words (hyp/truth ratio), wer (rough), coverage (share of
truth words found in the hyp, per window; "nothing swallowed"), spk_acc (share of
hyp words at the right speaker after best label mapping), changes (speaker changes truth/hyp)
and change_recall (truth changes with a hyp change within CHANGE_TOL_S), ts_med_s / ts_p90_s
(distance of each hyp segment start to the nearest truth turn start: where a click in the player
lands).
"""

import json
import re
import sys
from bisect import bisect_right
from collections import Counter

WER_WINDOW_S = 300.0  # WER is computed per window to stay linear-ish on multi-hour files
CHANGE_TOL_S = 1.0
TRUTH_TOL_S = 1.0  # a hyp word may be this far from the nearest truth turn


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def edit_distance(a: list[str], b: list[str]) -> int:
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
    return row[-1]


def hyp_words(segments: list[dict]) -> list[tuple[float, object, str]]:
    """(time, speaker, word); words are spread evenly over their segment."""
    out = []
    for s in segments:
        ws = words(s["text"])
        step = (s["end_s"] - s["start_s"]) / max(len(ws), 1)
        out += [(s["start_s"] + (i + 0.5) * step, s["speaker"], w) for i, w in enumerate(ws)]
    return out


def truth_speaker(turns: list[dict], t: float) -> str | None:
    """Main (longest) turn covering t, else the nearest within TRUTH_TOL_S."""
    covering = [x for x in turns if x["start_s"] <= t <= x["end_s"]]
    if covering:
        return max(covering, key=lambda x: x["end_s"] - x["start_s"])["speaker"]
    near = min(turns, key=lambda x: min(abs(t - x["start_s"]), abs(t - x["end_s"])))
    gap = min(abs(t - near["start_s"]), abs(t - near["end_s"]))
    return near["speaker"] if gap <= TRUTH_TOL_S else None


def best_mapping(pairs: Counter) -> dict:
    """hyp label -> truth speaker, one-to-one, greedily by co-occurrence.

    ponytail: greedy instead of Hungarian; can be off by a few words when two labels tie.
    """
    mapping, used = {}, set()
    for (h, t), _ in pairs.most_common():
        if h not in mapping and t not in used:
            mapping[h] = t
            used.add(t)
    return mapping


def changes(seq: list[tuple[float, object]]) -> list[float]:
    return [t for (t, s), (_, p) in zip(seq[1:], seq[:-1]) if s != p]


def score(truth: dict, hyp: dict) -> dict:
    main = [x for x in truth["turns"] if not x.get("interjection")]
    hw = hyp_words(hyp["segments"])
    pairs = Counter()
    for t, spk, _ in hw:
        ts = truth_speaker(truth["turns"], t)
        if ts is not None:
            pairs[(spk, ts)] += 1
    mapping = best_mapping(pairs)
    right = sum(c for (h, t), c in pairs.items() if mapping.get(h) == t)
    errors = n_truth = covered = 0
    end = truth["duration_s"]
    w = 0.0
    while w < end:
        tw = [
            y
            for x in truth["turns"]
            if w <= x["start_s"] < w + WER_WINDOW_S
            for y in words(x["text"])
        ]
        hws = [y for t, _, y in hw if w <= t < w + WER_WINDOW_S]
        errors += edit_distance(tw, hws)
        covered += sum((Counter(tw) & Counter(hws)).values())
        n_truth += len(tw)
        w += WER_WINDOW_S
    truth_changes = changes([(x["start_s"], x["speaker"]) for x in main])
    hyp_changes = sorted(changes([(s["start_s"], s["speaker"]) for s in hyp["segments"]]))
    hit = 0
    for t in truth_changes:
        i = bisect_right(hyp_changes, t)
        near = hyp_changes[max(i - 1, 0) : i + 1]
        hit += any(abs(t - h) <= CHANGE_TOL_S for h in near)
    starts = sorted(x["start_s"] for x in truth["turns"])
    dev = sorted(min(abs(s["start_s"] - t) for t in starts) for s in hyp["segments"]) or [0.0]
    return {
        "language": f"{truth['language']}/{hyp.get('language')}",
        "lang_ok": truth["language"] == hyp.get("language"),
        "speakers": f"{truth['speakers']}/{len({s['speaker'] for s in hyp['segments']})}",
        "words": round(len(hw) / max(n_truth, 1), 3),
        "wer": round(errors / max(n_truth, 1), 3),
        "coverage": round(covered / max(n_truth, 1), 3),
        "spk_acc": round(right / max(sum(pairs.values()), 1), 3),
        "changes": f"{len(truth_changes)}/{len(hyp_changes)}",
        "change_recall": round(hit / max(len(truth_changes), 1), 3),
        "ts_med_s": round(dev[len(dev) // 2], 2),
        "ts_p90_s": round(dev[int(len(dev) * 0.9)], 2),
    }


def selftest() -> None:
    truth = {"language": "de", "speakers": 2, "duration_s": 10.0, "turns": [
        {"speaker": "S1", "start_s": 0.0, "end_s": 4.0, "text": "eins zwei drei vier"},
        {"speaker": "S2", "start_s": 5.0, "end_s": 9.0, "text": "fünf sechs sieben acht"},
    ]}  # fmt: skip
    perfect = {"language": "de", "segments": [
        {"start_s": 0.0, "end_s": 4.0, "speaker": 1, "text": "Eins, zwei, drei, vier."},
        {"start_s": 5.0, "end_s": 9.0, "speaker": 0, "text": "fünf sechs sieben acht"},
    ]}  # fmt: skip
    r = score(truth, perfect)
    assert r["wer"] == 0 and r["spk_acc"] == 1 and r["change_recall"] == 1 and r["lang_ok"], r
    assert r["ts_med_s"] == 0 and r["coverage"] == 1, r
    merged = {"language": "en", "segments": [
        {"start_s": 0.0, "end_s": 9.0, "speaker": "A", "text": "eins zwei drei fünf sechs sieben acht"},
    ]}  # fmt: skip
    r = score(truth, merged)
    assert r["speakers"] == "2/1" and r["change_recall"] == 0 and not r["lang_ok"], r
    assert 0.1 < r["wer"] < 0.2 and r["spk_acc"] < 0.75, r
    assert edit_distance(list("kitten"), list("sitting")) == 3
    print("selftest ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest()
    else:
        t, h = (json.loads(open(p, encoding="utf-8").read()) for p in sys.argv[1:3])
        print(json.dumps(score(t, h)))
