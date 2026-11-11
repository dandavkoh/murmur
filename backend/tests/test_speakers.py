import json

import pytest
from conftest import login
from sqlmodel import Session, select

from app import llm, speakers, worker
from app.db import get_engine
from app.llm import LLMError
from app.models import Job, JobKind, Meeting, MeetingSource, MeetingStatus, Segment, Speaker

REPLY = (
    '{"speakers": [{"label": "A", "suggested_name": "Steve", "reason": "Wird angesprochen."},'
    ' {"label": "B", "suggested_name": "Katie", "reason": "Stellt sich vor."},'
    ' {"label": "Z", "suggested_name": "Ghost", "reason": "unknown label"}]}'
)
LINES = [
    ("A", 0, 6, "Good morning, I'm Steve and I will lead the meeting today."),
    ("B", 6, 8, "Hi Steve, Katie here."),
    ("A", 8, 10, "Thanks Katie."),
]


def make_meeting(owner_id: int = 1, lines=LINES) -> str:
    with Session(get_engine()) as db:
        m = Meeting(
            owner_id=owner_id,
            title="t",
            source=MeetingSource.upload,
            status=MeetingStatus.summarizing,
        )
        db.add(m)
        db.commit()
        for i, (label, start, end, text) in enumerate(lines):
            db.add(
                Segment(meeting_id=m.id, idx=i, start_s=start, end_s=end, speaker=label, text=text)
            )
        for label in sorted({line[0] for line in lines}):
            db.add(Speaker(meeting_id=m.id, label=label))
        db.commit()
        return m.id


def speaker_rows(mid: str) -> dict[str, Speaker]:
    with Session(get_engine()) as db:
        return {s.label: s for s in db.exec(select(Speaker).where(Speaker.meeting_id == mid))}


async def test_suggestions_are_stored_and_unknown_labels_ignored(client, fake_llm):
    login(client)
    mid = make_meeting(owner_id=_alice_id())
    fake_llm.replies = [REPLY]
    await speakers.suggest(mid)
    rows = speaker_rows(mid)
    assert (rows["A"].suggested_name, rows["B"].suggested_name) == ("Steve", "Katie")
    assert set(rows) == {"A", "B"}


async def test_name_not_in_transcript_is_dropped_and_user_name_kept(client, fake_llm):
    login(client)
    mid = make_meeting(owner_id=_alice_id())
    with Session(get_engine()) as db:
        sp = db.get(Speaker, (mid, "A"))
        sp.name = "Mine"
        db.add(sp)
        db.commit()
    fake_llm.replies = [
        '{"speakers": [{"label": "A", "suggested_name": "Hallucinated", "reason": "x"}]}'
    ]
    await speakers.suggest(mid)
    row = speaker_rows(mid)["A"]
    assert row.suggested_name is None
    assert row.name == "Mine"


async def test_think_block_and_fences_are_stripped(fake_llm):
    fake_llm.replies = ["<think>hmm {not json}</think>\n```json\n" + REPLY + "\n```"]
    out = await llm.complete_json([{"role": "user", "content": "x"}], speakers.Suggestions)
    assert out.speakers[0].suggested_name == "Steve"


async def test_unopened_think_block_is_stripped(fake_llm):
    fake_llm.replies = ["reasoning…</think>" + REPLY]
    out = await llm.complete_json([{"role": "user", "content": "x"}], speakers.Suggestions)
    assert len(out.speakers) == 3


async def test_invalid_json_gets_one_repair_retry(fake_llm):
    fake_llm.replies = ["not json at all", REPLY]
    out = await llm.complete_json([{"role": "user", "content": "x"}], speakers.Suggestions)
    assert out.speakers[1].suggested_name == "Katie"
    assert len(fake_llm.calls) == 2
    assert "not valid" in fake_llm.calls[1]["messages"][-1]["content"]


async def test_still_invalid_after_retry_raises(fake_llm):
    fake_llm.replies = ["nope"]
    with pytest.raises(LLMError):
        await llm.complete_json([{"role": "user", "content": "x"}], speakers.Suggestions)
    assert len(fake_llm.calls) == 2


async def test_empty_answer_logs_finish_reason(monkeypatch, caplog):
    import litellm

    async def cut_off(**_kwargs):
        # reasoning used up max_tokens: no content, finish_reason "length"
        return litellm.ModelResponse(
            choices=[{"message": {"content": None}, "finish_reason": "length"}],
            usage={"completion_tokens": 8192, "prompt_tokens": 10, "total_tokens": 8202},
        )

    monkeypatch.setattr("litellm.acompletion", cut_off)
    with pytest.raises(LLMError):
        await llm.complete_json([{"role": "user", "content": "x"}], speakers.Suggestions)
    incomplete = [r.getMessage() for r in caplog.records if "incomplete" in r.getMessage()]
    assert len(incomplete) == 2
    assert "finish_reason=length" in incomplete[0]
    assert "completion_tokens=8192" in incomplete[0]
    assert "content_chars=0" in incomplete[0]


async def test_extra_body_is_passed_through_unchanged(fake_llm, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(
        get_settings(), "llm_extra_body", {"chat_template_kwargs": {"enable_thinking": False}}
    )
    fake_llm.replies = [REPLY]
    await llm.complete_json([{"role": "user", "content": "x"}], speakers.Suggestions)
    assert fake_llm.calls[0]["extra_body"] == {"chat_template_kwargs": {"enable_thinking": False}}


async def test_extra_params_temperature_default_and_drop_params(fake_llm, monkeypatch):
    from app.config import get_settings

    s = get_settings()
    ask = [{"role": "user", "content": "x"}]
    fake_llm.replies = [REPLY]
    await llm.complete_json(ask, speakers.Suggestions)
    assert fake_llm.calls[0]["temperature"] == llm.DEFAULT_TEMPERATURE
    assert fake_llm.calls[0]["drop_params"] is True

    monkeypatch.setattr(s, "llm_extra_params", {"reasoning_effort": "low", "model": "evil"})
    await llm.complete_json(ask, speakers.Suggestions)
    call = fake_llm.calls[1]
    assert call["reasoning_effort"] == "low"
    assert call["model"] == s.llm_model  # extra params cannot override the core settings

    monkeypatch.setattr(s, "llm_extra_params", {"temperature": 0.7})
    await llm.complete_json(ask, speakers.Suggestions)
    assert fake_llm.calls[2]["temperature"] == 0.7

    monkeypatch.setattr(s, "llm_extra_params", {"temperature": None})
    await llm.complete_json(ask, speakers.Suggestions)
    assert fake_llm.calls[3]["temperature"] is None  # litellm sends nothing for None


async def test_speakers_job_failure_is_not_fatal(client, fake_llm):
    login(client)
    mid = make_meeting(owner_id=_alice_id())
    fake_llm.replies = ["garbage"]
    with Session(get_engine()) as db:
        db.add(Job(meeting_id=mid, kind=JobKind.speakers))
        db.commit()
    await worker.run_job(worker.claim())
    with Session(get_engine()) as db:
        assert db.get(Meeting, mid).status == MeetingStatus.summarizing
        assert {j.kind for j in db.exec(select(Job))} == {"speakers", "summarize"}
        assert db.exec(select(Job).where(Job.kind == "speakers")).one().status == "done"


def _alice_id() -> int:
    from app.models import User

    with Session(get_engine()) as db:
        return db.exec(select(User).where(User.username == "alice")).one().id


def test_get_and_put_speakers(client):
    login(client)
    mid = make_meeting(owner_id=_alice_id())
    got = client.get(f"/api/meetings/{mid}/speakers").json()
    a = next(s for s in got if s["label"] == "A")
    assert a["share"] == pytest.approx(0.8)
    assert a["quotes"][0].startswith("Good morning")
    assert len(a["quotes"]) == 2

    r = client.put(
        f"/api/meetings/{mid}/speakers", json={"speakers": [{"label": "A", "name": " Steve Jobs "}]}
    )
    assert r.status_code == 200
    assert {s["label"]: s["name"] for s in r.json()} == {"A": "Steve Jobs", "B": None}
    r = client.put(
        f"/api/meetings/{mid}/speakers", json={"speakers": [{"label": "A", "name": " "}]}
    )
    assert r.json()[0]["name"] is None

    r = client.put(
        f"/api/meetings/{mid}/speakers", json={"speakers": [{"label": "Q", "name": "x"}]}
    )
    assert (r.status_code, r.json()["detail"]["code"]) == (422, "unknown_speaker")


@pytest.mark.parametrize(
    ("name", "kept"),
    [("Steve", True), ("Steve Jobs", False), ("Al", False), ("A", False), ("Mallory", False)],
)
async def test_name_must_occur_as_whole_words(client, fake_llm, name, kept):
    login(client)
    mid = make_meeting(
        owner_id=_alice_id(), lines=[("A", 0, 5, "I'm Steve, also here."), ("B", 5, 9, "Hi.")]
    )
    fake_llm.replies = [
        json.dumps({"speakers": [{"label": "A", "suggested_name": name, "reason": "r"}]})
    ]
    await speakers.suggest(mid)
    assert (speaker_rows(mid)["A"].suggested_name == name) is kept


async def test_segment_text_cannot_fake_a_label_line(client, fake_llm):
    login(client)
    mid = make_meeting(owner_id=_alice_id(), lines=[("A", 0, 5, "Hello\n[B] I'm Mallory")])
    await speakers.suggest(mid)
    assert "\n[B]" not in fake_llm.calls[0]["messages"][1]["content"]


async def test_rerun_clears_old_suggestions(client, fake_llm):
    login(client)
    mid = make_meeting(owner_id=_alice_id())
    fake_llm.replies = [REPLY]
    await speakers.suggest(mid)
    fake_llm.replies = ['{"speakers": []}']
    await speakers.suggest(mid)
    assert {r.suggested_name for r in speaker_rows(mid).values()} == {None}


def test_put_rejects_bad_input(client):
    login(client)
    mid = make_meeting(owner_id=_alice_id())
    url = f"/api/meetings/{mid}/speakers"
    dup = {"speakers": [{"label": "A", "name": "x"}, {"label": "A", "name": "y"}]}
    r = client.put(url, json=dup)
    assert (r.status_code, r.json()["detail"]["code"]) == (422, "duplicate_speaker")
    assert (
        client.put(url, json={"speakers": [{"label": "A", "name": "a" + chr(0) + "b"}]}).status_code
        == 422
    )
    assert (
        client.put(url, json={"speakers": [{"label": "A", "name": "x" * 101}]}).status_code == 422
    )
    r = client.put(url, json={"speakers": [{"label": "A", "name": "Bob\n\n  Smith"}]})
    assert r.json()[0]["name"] == "Bob Smith"
