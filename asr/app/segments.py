"""Pure functions: words + speaker turns -> transcript segments (roadmap-asr.md, "Verfahren")."""

from collections.abc import Hashable, Sequence
from typing import NamedTuple

PAUSE_S = 1.5  # a pause this long starts a new segment
MAX_SEGMENT_S = 30.0  # longer segments are cut at the next sentence end
SENTENCE_END = (".", "?", "!")


class Word(NamedTuple):
    start: float
    end: float
    text: str  # as Whisper emits it, usually with a leading space


class Turn(NamedTuple):
    start: float
    end: float
    speaker: Hashable  # opaque diarization label


def _overlap(w: Word, t: Turn) -> float:
    return min(w.end, t.end) - max(w.start, t.start)


def _gap(w: Word, t: Turn) -> float:
    return max(t.start - w.end, w.start - t.end)


def assign_speakers(words: Sequence[Word], turns: Sequence[Turn]) -> list[Hashable | None]:
    """Speaker per word: the turn with the largest overlap, else the nearest turn in time.

    Words must be in time order, turns must not overlap each other (pyannote's exclusive
    diarization); then one forward sweep replaces a words x turns scan. None if there are no turns.
    """
    turns = sorted(turns)
    labels: list[Hashable | None] = []
    first = 0  # first turn that ends after the current word starts
    for w in words:
        while first < len(turns) and turns[first].end <= w.start:
            first += 1
        best, best_overlap = None, 0.0
        k = first
        while k < len(turns) and turns[k].start < w.end:
            if (o := _overlap(w, turns[k])) > best_overlap:
                best, best_overlap = turns[k], o
            k += 1
        if best is None:  # in a gap: the turn before or the one after, whichever is closer
            best = min(turns[max(first - 1, 0) : first + 1], key=lambda t: _gap(w, t), default=None)
        labels.append(None if best is None else best.speaker)
    return labels


def build_segments(words: Sequence[Word], speakers: Sequence[Hashable | None]) -> list[dict]:
    """Group words into segments: new segment on speaker change, on a pause >= PAUSE_S, or at a
    sentence end once the segment is >= MAX_SEGMENT_S long. Speaker ids are ints from 0 in order
    of first appearance."""
    ids: dict[Hashable | None, int] = {}
    segments: list[dict] = []
    for w, label in zip(words, speakers, strict=True):
        speaker = ids.setdefault(label, len(ids))
        cur = segments[-1] if segments else None
        long_sentence_done = cur is not None and (
            cur["end_s"] - cur["start_s"] >= MAX_SEGMENT_S and cur["text"].endswith(SENTENCE_END)
        )
        if (
            cur is None
            or cur["speaker"] != speaker
            or w.start - cur["end_s"] >= PAUSE_S
            or long_sentence_done
        ):
            segments.append(
                {
                    "start_s": round(w.start, 2),
                    "end_s": round(w.end, 2),
                    "speaker": speaker,
                    "text": w.text.strip(),
                }
            )
        else:
            cur["end_s"] = round(w.end, 2)
            cur["text"] = (cur["text"] + w.text).strip()
    return segments


def even_words(start: float, end: float, text: str) -> list[Word]:
    """Words of a segment without word timestamps, spread evenly over its time span."""
    parts = text.split()
    step = (end - start) / max(len(parts), 1)
    return [Word(start + i * step, start + (i + 1) * step, " " + p) for i, p in enumerate(parts)]
