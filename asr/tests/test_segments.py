import random

import pytest

from app.segments import (
    MAX_SEGMENT_S,
    PAUSE_S,
    Turn,
    Word,
    assign_speakers,
    build_segments,
    even_words,
)


def w(start, end, text="x"):
    return Word(start, end, " " + text)


# --- assign_speakers ---


def test_word_inside_a_turn_gets_its_speaker():
    turns = [Turn(0, 5, "A"), Turn(5, 10, "B")]
    assert assign_speakers([w(1, 2), w(6, 7)], turns) == ["A", "B"]


def test_word_across_a_change_gets_the_larger_overlap():
    turns = [Turn(0, 5, "A"), Turn(5, 10, "B")]
    assert assign_speakers([w(4.0, 5.4), w(4.8, 6.0)], turns) == ["A", "B"]


def test_word_spanning_several_short_turns_gets_the_longest():
    turns = [Turn(0, 1.1, "A"), Turn(1.1, 1.3, "B"), Turn(1.3, 1.5, "C"), Turn(1.5, 3, "B")]
    assert assign_speakers([w(1.0, 1.6)], turns) == ["B"]  # B: 0.2 + 0.1 > A 0.1, C 0.2


def test_word_in_a_gap_gets_the_nearest_turn():
    turns = [Turn(0, 2, "A"), Turn(6, 8, "B")]
    assert assign_speakers([w(2.5, 3), w(4.8, 5.5)], turns) == ["A", "B"]


def test_word_before_first_and_after_last_turn():
    turns = [Turn(5, 6, "A"), Turn(7, 8, "B")]
    assert assign_speakers([w(0, 1), w(20, 21)], turns) == ["A", "B"]


def test_no_turns_gives_none():
    assert assign_speakers([w(0, 1)], []) == [None]
    assert assign_speakers([], [Turn(0, 1, "A")]) == []


def test_unsorted_turns_are_fine():
    turns = [Turn(5, 10, "B"), Turn(0, 5, "A")]
    assert assign_speakers([w(1, 2), w(6, 7)], turns) == ["A", "B"]


def brute_force(words, turns):
    out = []
    for x in words:
        best = max(turns, key=lambda t: min(x.end, t.end) - max(x.start, t.start), default=None)
        if best is None:
            out.append(None)
        elif min(x.end, best.end) - max(x.start, best.start) > 0:
            out.append(best.speaker)
        else:
            out.append(min(turns, key=lambda t: max(t.start - x.end, x.start - t.end)).speaker)
    return out


@pytest.mark.parametrize("seed", range(30))
def test_sweep_matches_brute_force(seed):
    rnd = random.Random(seed)
    turns, t = [], 0.0
    for _ in range(rnd.randint(1, 30)):
        t += rnd.choice([0, 0, rnd.uniform(0, 3)])  # gaps or back to back
        d = rnd.uniform(0.05, 4)
        turns.append(Turn(t, t + d, rnd.choice("ABCD")))
        t += d
    words, t = [], 0.0
    for _ in range(rnd.randint(0, 80)):
        t += rnd.uniform(0, 1)
        d = rnd.uniform(0.05, 1.2)
        words.append(Word(t, t + d, " x"))
        t += d
    got = assign_speakers(words, turns)
    want = brute_force(words, turns)
    # ties (equal overlap or distance) may resolve either way; only compare unambiguous words
    for x, g, b in zip(words, got, want, strict=True):
        if g != b:
            ov = sorted((min(x.end, t.end) - max(x.start, t.start) for t in turns), reverse=True)
            gaps = sorted(max(t.start - x.end, x.start - t.end) for t in turns)
            assert (len(ov) > 1 and abs(ov[0] - ov[1]) < 1e-9) or abs(gaps[0] - gaps[1]) < 1e-9


# --- build_segments ---


def test_speaker_change_starts_a_segment_mid_sentence():
    words = [w(0, 0.5, "Ich"), w(0.5, 1, "denke"), w(1, 1.5, "ja,"), w(1.5, 2, "genau.")]
    segs = build_segments(words, ["A", "A", "B", "B"])
    assert [(s["speaker"], s["text"]) for s in segs] == [(0, "Ich denke"), (1, "ja, genau.")]
    assert (segs[0]["start_s"], segs[0]["end_s"], segs[1]["start_s"]) == (0, 1, 1)


def test_pause_starts_a_segment():
    words = [w(0, 1, "a"), w(1 + PAUSE_S - 0.01, 3, "b"), w(3 + PAUSE_S, 5, "c")]
    segs = build_segments(words, ["A"] * 3)
    assert [s["text"] for s in segs] == ["a b", "c"]


def test_long_segment_is_cut_only_at_a_sentence_end():
    words = [w(i, i + 0.9, f"w{i}") for i in range(int(MAX_SEGMENT_S) + 5)]
    words[int(MAX_SEGMENT_S) + 2] = w(MAX_SEGMENT_S + 2, MAX_SEGMENT_S + 2.9, "end.")
    segs = build_segments(words, ["A"] * len(words))
    assert len(segs) == 2
    assert segs[0]["text"].endswith("end.")
    assert segs[1]["start_s"] == MAX_SEGMENT_S + 3


def test_short_segment_is_not_cut_at_sentence_end():
    words = [w(0, 1, "Ja."), w(1, 2, "Gut.")]
    assert len(build_segments(words, ["A", "A"])) == 1


def test_speaker_ids_follow_first_appearance():
    words = [w(i, i + 0.5) for i in range(5)]
    segs = build_segments(words, ["spk_7", "spk_2", "spk_7", None, "spk_2"])
    assert [s["speaker"] for s in segs] == [0, 1, 0, 2, 1]


def test_text_joins_whisper_words_and_times_are_rounded():
    words = [Word(0.123456, 0.5, " Hallo"), Word(0.5, 0.987654, " Welt"), Word(0.99, 1.0, "!")]
    assert build_segments(words, ["A"] * 3) == [
        {"start_s": 0.12, "end_s": 1.0, "speaker": 0, "text": "Hallo Welt!"}
    ]


def test_no_words_no_segments():
    assert build_segments([], []) == []


# --- even_words ---


def test_even_words_spreads_text_over_the_segment():
    got = even_words(10.0, 13.0, " eins zwei  drei ")
    assert [x.text for x in got] == [" eins", " zwei", " drei"]
    assert [(x.start, x.end) for x in got] == [(10, 11), (11, 12), (12, 13)]
    assert even_words(0, 1, "  ") == []
