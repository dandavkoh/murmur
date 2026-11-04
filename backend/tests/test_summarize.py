import json
import re

from conftest import login
from sqlmodel import Session, select
from test_speakers import _alice_id, make_meeting

from app import summarize, worker
from app.config import get_settings
from app.db import get_engine
from app.models import Job, JobKind, Meeting, MeetingStatus, Speaker, Summary, User
from app.summarize import Line, Partial, SummaryContent, chunk_lines, ground, pack_sections

VALID = {"S0001", "S0002", "S0042"}
LABELS = {"A", "B"}


def lines(n: int, step: float = 10.0) -> list[Line]:
    return [Line(f"S{i:04d}", i * step, (i + 1) * step, f"[S{i:04d}] x") for i in range(n)]


async def noop(progress: float, detail: str) -> None:
    return None


# --- chunking ---------------------------------------------------------------------------------


def test_chunks_cover_everything_and_respect_the_target():
    ls = lines(100)
    chunks = chunk_lines(ls, [10] * 100, target=100, overlap_s=30)
    assert {line.id for c in chunks for line in c} == {line.id for line in ls}
    assert all(len(c) * 10 <= 100 for c in chunks)
    assert chunks[0][0].id == "S0000" and chunks[-1][-1].id == "S0099"


def test_chunks_overlap_by_the_configured_time():
    chunks = chunk_lines(lines(100), [10] * 100, target=400, overlap_s=30)
    shared = {line.id for line in chunks[0]} & {line.id for line in chunks[1]}
    assert len(shared) == 3  # 30 s at 10 s per segment


def test_overlap_is_capped_by_tokens_and_progress_is_guaranteed():
    # 120 s overlap would swallow the whole chunk; the token cap keeps it moving
    chunks = chunk_lines(lines(50, step=1.0), [10] * 50, target=40, overlap_s=120)
    starts = [c[0].id for c in chunks]
    assert len(chunks) < 50
    assert starts == sorted(set(starts))


def test_oversized_segment_is_its_own_chunk():
    chunks = chunk_lines(lines(3), [5, 500, 5], target=50, overlap_s=0)
    assert [len(c) for c in chunks] == [1, 1, 1]


def test_single_chunk_when_everything_fits():
    assert len(chunk_lines(lines(5), [1] * 5, target=100)) == 1


def test_pack_sections_shrinks_every_level():
    groups = pack_sections([50, 50, 50, 50, 50], limit=60)
    assert all(len(g) >= 2 for g in groups[:-1])
    assert len(groups) < 5
    assert [i for g in groups for i in g] == [0, 1, 2, 3, 4]


# --- grounding: nothing without a valid reference survives ------------------------------------


def test_entries_without_valid_refs_are_dropped_and_counted():
    content = SummaryContent(
        decisions=[
            {"text": "real", "refs": ["S0042"]},
            {"text": "invented", "refs": ["S9999"]},
            {"text": "no refs", "refs": []},
        ],
        tasks=[{"text": "t", "owner": "@Z", "refs": ["s2"]}],
        topics=[{"title": "ghost", "refs": ["X1"]}],
        open_points=[{"text": "o", "refs": ["[S0001]", "S0001", "S7777"]}],
    )
    out, dropped = ground(content, VALID, LABELS)
    assert [d.text for d in out.decisions] == ["real"]
    assert out.topics == []
    assert dropped == 3
    assert out.tasks[0].refs == ["S0002"]  # normalised
    assert out.tasks[0].owner is None  # @Z is not a speaker
    assert out.open_points[0].refs == ["S0001"]  # de-duplicated, invalid ID removed


def test_owner_normalisation():
    def owner_of(owner: str) -> str | None:
        content = SummaryContent(tasks=[{"text": "t", "owner": owner, "refs": ["S0001"]}])
        return ground(content, VALID, LABELS)[0].tasks[0].owner

    assert owner_of("B") == "@B"
    assert owner_of("@A") == "@A"
    assert owner_of("Katie") == "Katie"
    assert owner_of("  ") is None


def test_deadline_must_be_backed_by_the_cited_text():
    texts = {"S0001": "bis Ende November ist okay", "S0002": "am Freitag"}

    def due_of(due: str, ref: str, **kw) -> str | None:
        content = SummaryContent(tasks=[{"text": "t", "due": due, "refs": [ref]}])
        return ground(content, VALID, LABELS, **kw)[0].tasks[0].due

    assert due_of("Ende November", "S0001", texts=texts) == "Ende November"
    assert due_of("30. November", "S0001", texts=texts) is None  # sharpened: not spoken
    assert due_of("Freitag", "S0001", texts=texts) is None  # not in the cited segment
    assert due_of("Freitag", "S0002", texts=texts) == "Freitag"
    # reduce step: only deadlines of the merged input entries survive
    assert due_of("freitag", "S0002", known_dues={"freitag"}) == "freitag"
    assert due_of("Montag", "S0002", known_dues={"freitag"}) is None


def test_owner_name_must_be_spoken_in_cited_text_or_a_merged_input():
    def owner_of(owner: str, **kw) -> str | None:
        content = SummaryContent(tasks=[{"text": "t", "owner": owner, "refs": ["S0001"]}])
        return ground(content, VALID, LABELS, **kw)[0].tasks[0].owner

    texts = {"S0001": "Markus, kannst du das machen?"}
    assert owner_of("Markus", texts=texts) == "Markus"
    assert owner_of("Hubert", texts=texts) is None
    assert owner_of("@B", texts=texts) == "@B"  # speakers are checked against the labels
    assert owner_of("Markus", known_owners={"markus"}) == "Markus"
    assert owner_of("Hubert", known_owners={"markus"}) is None


def test_huge_ref_number_is_just_invalid():
    content = SummaryContent(decisions=[{"text": "d", "refs": ["S" + "9" * 5000]}])
    assert ground(content, VALID, LABELS)[1] == 1


# --- single pass -------------------------------------------------------------------------------

SINGLE_REPLY = json.dumps(
    {
        "title": "Angebot Müller",
        "summary": "Es ging um das Angebot.",
        "decisions": [
            {"text": "Angebot raus", "refs": ["S0001"]},
            {"text": "Erfunden", "refs": ["S9"]},
        ],
        "tasks": [{"text": "Angebot senden", "owner": "@B", "due": "Freitag", "refs": ["S0002"]}],
    }
)


def stored(mid: str) -> list[Summary]:
    with Session(get_engine()) as db:
        return list(db.exec(select(Summary).where(Summary.meeting_id == mid)))


def set_title(mid: str, title: str) -> None:
    with Session(get_engine()) as db:
        m = db.get(Meeting, mid)
        m.title = title
        db.add(m)
        db.commit()


async def test_single_pass_stores_grounded_summary_and_adopts_default_title(client, fake_llm):
    login(client)
    mid = make_meeting(owner_id=_alice_id())
    set_title(mid, "Meeting 04.11.2026 13:25")
    fake_llm.replies = [SINGLE_REPLY]

    assert await summarize.summarize(mid, noop) == 1
    (row,) = stored(mid)
    assert [d["text"] for d in row.content["decisions"]] == ["Angebot raus"]
    assert row.content["tasks"][0]["owner"] == "@B"
    assert len(fake_llm.calls) == 1
    with Session(get_engine()) as db:
        assert db.get(Meeting, mid).title == "Angebot Müller"


async def test_user_title_is_kept_and_rerun_adds_a_version(client, fake_llm):
    login(client)
    mid = make_meeting(owner_id=_alice_id())  # title "t" counts as set by the user
    fake_llm.replies = [SINGLE_REPLY]
    await summarize.summarize(mid, noop)
    await summarize.summarize(mid, noop)
    assert [s.version for s in stored(mid)] == [1, 2]
    with Session(get_engine()) as db:
        assert db.get(Meeting, mid).title == "t"


async def test_prompt_uses_placeholders_not_speaker_names(client, fake_llm):
    login(client)
    mid = make_meeting(owner_id=_alice_id())
    with Session(get_engine()) as db:
        sp = db.get(Speaker, (mid, "A"))
        sp.name = "Secret Name"
        db.add(sp)
        db.commit()
    fake_llm.replies = [SINGLE_REPLY]
    await summarize.summarize(mid, noop)
    sent = json.dumps(fake_llm.calls[0]["messages"])
    assert "Secret Name" not in sent
    assert "@A" in sent and "[S0000 00:00:00 A]" in sent


# --- map -> reduce -----------------------------------------------------------------------------


class ScriptedLLM:
    """Answers map and reduce calls by looking at what it is asked (no network, no litellm)."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def __call__(self, messages, schema):
        system, user = messages[0]["content"], messages[1]["content"]
        ids = sorted(set(re.findall(r"S\d{4}", user)))
        if system.startswith("You extract"):
            self.calls.append("map")
            return Partial(
                decisions=[{"text": f"d {ids[0]}", "refs": [ids[0]]}],
                open_points=[{"text": "invented", "refs": ["S9999"]}],
            )
        self.calls.append("reduce")
        return SummaryContent(
            title="T",
            summary="s",
            decisions=[{"text": f"d {i}", "refs": [i]} for i in ids[::2]]
            + [{"text": "fantasy", "refs": ["S9999"]}],
        )


def small_context(monkeypatch, room: int) -> None:
    """Context window with only `room` tokens of input space in the (longest) reduce prompt."""
    s = get_settings()
    monkeypatch.setattr(s, "llm_max_output_tokens", 200)
    overhead = summarize.count_tokens(summarize.system_prompt("summary_reduce"))
    monkeypatch.setattr(s, "llm_context_tokens", 200 + summarize.SLACK_TOKENS + overhead + room)


def long_meeting(owner_id: int, n: int = 60) -> str:
    rows = [
        ("A" if i % 2 else "B", i * 20, i * 20 + 19, f"Satz Nummer {i}. " * 2) for i in range(n)
    ]
    return make_meeting(owner_id=owner_id, lines=rows)


async def test_map_reduce_path_with_small_context(client, monkeypatch):
    login(client)
    mid = long_meeting(_alice_id())
    small_context(monkeypatch, room=1500)
    fake = ScriptedLLM()
    monkeypatch.setattr("app.llm.complete_json", fake)
    reports = []

    async def report(progress, detail):
        reports.append(detail)

    await summarize.summarize(mid, report)
    assert fake.calls.count("map") > 1
    assert fake.calls[-1] == "reduce"
    assert any(d.startswith("Fasse Abschnitt 1/") for d in reports)
    (row,) = stored(mid)
    ids = {f"S{i:04d}" for i in range(60)}
    assert row.content["decisions"]
    assert all(set(d["refs"]) <= ids for d in row.content["decisions"])
    dumped = json.dumps(row.content)
    assert "fantasy" not in dumped and "invented" not in dumped


async def test_hierarchical_reduce_when_partials_do_not_fit(client, monkeypatch):
    login(client)
    mid = long_meeting(_alice_id(), n=120)
    small_context(monkeypatch, room=400)
    fake = ScriptedLLM()
    monkeypatch.setattr("app.llm.complete_json", fake)
    await summarize.summarize(mid, noop)
    maps = fake.calls.count("map")
    assert maps > 4
    assert fake.calls.count("reduce") > 1, fake.calls  # intermediate merges + the final one
    assert all(call == "map" for call in fake.calls[:maps])
    assert stored(mid)[0].content["decisions"]


# --- worker & API ------------------------------------------------------------------------------


async def run_next() -> None:
    await worker.run_job(worker.claim())


def queue(mid: str, kind: JobKind) -> None:
    with Session(get_engine()) as db:
        db.add(Job(meeting_id=mid, kind=kind))
        db.commit()


async def test_summarize_job_finishes_meeting(client, fake_llm):
    login(client)
    mid = make_meeting(owner_id=_alice_id())
    fake_llm.replies = [SINGLE_REPLY]
    queue(mid, JobKind.summarize)
    await run_next()
    with Session(get_engine()) as db:
        m = db.get(Meeting, mid)
        assert (m.status, m.progress) == (MeetingStatus.done, 1.0)
        assert db.exec(select(Job)).one().status == "done"
    assert len(stored(mid)) == 1


async def test_failed_summary_gives_german_message(client, fake_llm, monkeypatch):
    login(client)
    mid = make_meeting(owner_id=_alice_id())
    fake_llm.replies = ["garbage"]
    monkeypatch.setattr(get_settings(), "job_max_attempts", 1)
    queue(mid, JobKind.summarize)
    await run_next()
    with Session(get_engine()) as db:
        m = db.get(Meeting, mid)
        assert m.status == MeetingStatus.failed
        assert m.error == worker.SUMMARY_FAILED_MESSAGE
    assert stored(mid) == []


async def test_first_summary_queues_mail_when_wanted(client, fake_llm, monkeypatch):
    login(client)
    uid = _alice_id()
    mid = make_meeting(owner_id=uid)
    monkeypatch.setattr(get_settings(), "smtp_host", "smtp.invalid")
    with Session(get_engine()) as db:
        u = db.get(User, uid)
        u.email_summary = True
        db.add(u)
        db.commit()
    queue(mid, JobKind.summarize)
    fake_llm.replies = [SINGLE_REPLY]
    await run_next()
    await run_next()  # the email stub must not fail the meeting
    with Session(get_engine()) as db:
        assert {j.kind for j in db.exec(select(Job))} == {"summarize", "email"}
        assert db.get(Meeting, mid).status == MeetingStatus.done


async def test_api_get_and_regenerate(client, fake_llm):
    login(client)
    mid = make_meeting(owner_id=_alice_id())
    url = f"/api/meetings/{mid}/summary"
    assert client.get(url).json()["detail"]["code"] == "summary_not_found"
    r = client.post(f"{url}/regenerate")  # still `summarizing`, not `done`
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "not_done")

    with Session(get_engine()) as db:
        m = db.get(Meeting, mid)
        m.status = MeetingStatus.done
        db.add(m)
        db.commit()
    fake_llm.replies = [SINGLE_REPLY]
    r = client.post(f"{url}/regenerate")
    assert (r.status_code, r.json()["status"]) == (202, "summarizing")
    assert client.post(f"{url}/regenerate").status_code == 409  # second click: no second job
    await run_next()
    body = client.get(url).json()
    assert body["version"] == 1
    assert body["content"]["decisions"][0]["refs"] == ["S0001"]
    client.post(f"{url}/regenerate")
    await run_next()
    assert client.get(url).json()["version"] == 2


async def test_rerun_of_speakers_job_does_not_queue_a_second_summarize_job(client, fake_llm):
    login(client)
    mid = make_meeting(owner_id=_alice_id())
    for _ in range(2):  # a crash after the chain step re-runs the job
        queue(mid, JobKind.speakers)
        await run_next()
    with Session(get_engine()) as db:
        kinds = [j.kind for j in db.exec(select(Job))]
    assert kinds.count("summarize") == 1
