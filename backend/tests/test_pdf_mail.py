import email
import email.policy
import socket
from pathlib import Path

import pytest
from aiosmtpd.controller import Controller
from conftest import login
from sqlmodel import Session, select
from test_speakers import _alice_id, make_meeting

from app import mail, pdf, worker
from app.config import get_settings
from app.db import get_engine
from app.models import Job, JobKind, JobStatus, Meeting, MeetingStatus, Speaker, Summary, User

CONTENT = {
    "title": "Angebot",
    "summary": "@A leitete das Treffen, @B sagte zu.",
    "topics": [{"title": "Angebot", "summary": "@B kümmert sich.", "refs": ["S0001"]}],
    "decisions": [{"text": "Angebot <raus>", "refs": ["S0001"]}],
    "tasks": [
        {"text": "Angebot senden", "owner": "@B", "due": "Freitag", "refs": ["S0001"]},
        {"text": "Ohne Zuständigen", "owner": None, "due": None, "refs": ["S0001"]},
    ],
    "open_points": [{"text": "Preis offen (@Z)", "refs": ["S0001"]}],
    "next_steps": [],
}


def has_weasyprint() -> bool:
    try:
        import weasyprint  # noqa: F401
    except (ImportError, OSError):  # pango missing (e.g. a bare Windows install): run in Docker
        return False
    return True


needs_weasyprint = pytest.mark.skipif(not has_weasyprint(), reason="WeasyPrint libs unavailable")


def meeting_with_summary(name_b: str | None = "Katrin") -> str:
    mid = make_meeting(owner_id=_alice_id())
    with Session(get_engine()) as db:
        sp = db.get(Speaker, (mid, "B"))
        sp.name = name_b
        db.add(sp)
        db.add(Summary(meeting_id=mid, version=1, model="m", content=CONTENT))
        db.commit()
    return mid


def set_user(**fields) -> None:
    with Session(get_engine()) as db:
        user = db.get(User, _alice_id())
        for key, value in fields.items():
            setattr(user, key, value)
        db.add(user)
        db.commit()


# --- report & template (no WeasyPrint needed) --------------------------------------------------


def test_report_replaces_speaker_labels_with_names(client):
    login(client)
    report = pdf.load_report(meeting_with_summary())
    assert report.summary == "Sprecher A leitete das Treffen, Katrin sagte zu."
    assert report.tasks[0]["owner"] == "Katrin"
    assert report.tasks[1]["owner"] is None
    assert report.open_points == ["Preis offen (@Z)"]  # unknown labels stay untouched


def test_html_has_task_table_and_escapes_text(client):
    login(client)
    html = pdf.render_html(pdf.load_report(meeting_with_summary()))
    assert '<th class="what">Was</th>' in html and "Wer" in html and "Bis" in html
    assert "Freitag" in html and "Katrin" in html
    assert "&lt;raus&gt;" in html and "<raus>" not in html


def test_report_without_summary_is_none(client):
    login(client)
    assert pdf.load_report(make_meeting(owner_id=_alice_id())) is None


def test_duration_format():
    assert pdf.format_duration(None) == ""
    assert pdf.format_duration(20) == "< 1 min"
    assert pdf.format_duration(45 * 60) == "45 min"
    assert pdf.format_duration(5520) == "1 h 32 min"


# --- PDF ---------------------------------------------------------------------------------------


@needs_weasyprint
def test_pdf_is_rendered_cached_and_follows_speaker_renames(client):
    login(client)
    mid = meeting_with_summary()
    first = pdf.get_pdf(pdf.load_report(mid))
    assert first.read_bytes().startswith(b"%PDF")
    assert pdf.get_pdf(pdf.load_report(mid)) == first  # cache hit
    with Session(get_engine()) as db:
        sp = db.get(Speaker, (mid, "B"))
        sp.name = "Kathi"
        db.add(sp)
        db.commit()
    second = pdf.get_pdf(pdf.load_report(mid))
    assert second != first and not first.exists()  # new name -> new file, stale one removed
    assert len(list(second.parent.glob(f"{mid}-v*.pdf"))) == 1


@needs_weasyprint
def test_pdf_endpoint(client):
    login(client)
    mid = meeting_with_summary()
    r = client.get(f"/api/meetings/{mid}/summary.pdf")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")
    assert ".pdf" in r.headers["content-disposition"]


def test_pdf_endpoint_without_summary_is_404(client):
    login(client)
    r = client.get(f"/api/meetings/{make_meeting(owner_id=_alice_id())}/summary.pdf")
    assert (r.status_code, r.json()["detail"]["code"]) == (404, "summary_not_found")


# --- mail --------------------------------------------------------------------------------------


class Inbox:
    def __init__(self) -> None:
        self.messages: list = []

    async def handle_DATA(self, server, session, envelope):  # noqa: N802, ANN001, ARG002
        parsed = email.message_from_bytes(envelope.content, policy=email.policy.default)
        self.messages.append((envelope.rcpt_tos, parsed))
        return "250 OK"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def fake_pdf(monkeypatch, tmp_path):
    """The mail tests do not need WeasyPrint: the PDF is a stub file."""
    stub = tmp_path / "x.pdf"
    stub.write_bytes(b"%PDF-fake")
    monkeypatch.setattr(pdf, "get_pdf", lambda report: stub)


@pytest.fixture
def smtp(monkeypatch, fake_pdf):
    """Local SMTP server (aiosmtpd) + settings pointing at it."""
    inbox = Inbox()
    port = free_port()
    controller = Controller(inbox, hostname="127.0.0.1", port=port)
    controller.start()
    settings = get_settings()
    monkeypatch.setattr(settings, "smtp_host", "127.0.0.1")
    monkeypatch.setattr(settings, "smtp_port", port)
    monkeypatch.setattr(settings, "smtp_starttls", False)
    yield inbox
    controller.stop()


def test_send_mail_to_owner_with_pdf_attached(client, smtp):
    login(client)
    set_user(email="alice@manner.de")
    mid = meeting_with_summary()
    assert client.post(f"/api/meetings/{mid}/email").status_code == 204
    ((rcpts, msg),) = smtp.messages
    assert rcpts == ["alice@manner.de"]
    assert msg["Subject"] == "Protokoll: t"
    assert msg["From"] == get_settings().smtp_from
    body = msg.get_body(("html",)).get_content()
    assert "Katrin" in body and "&lt;raus&gt;" in body
    (attachment,) = list(msg.iter_attachments())
    assert attachment.get_content_type() == "application/pdf"
    assert attachment.get_content().startswith(b"%PDF")


def test_viewer_gets_the_mail_not_the_owner(client, smtp):
    login(client)
    set_user(email="alice@manner.de")
    mid = meeting_with_summary()
    assert client.post(f"/api/meetings/{mid}/shares", json={"username": "bob"}).status_code == 201
    login(client, "bob")
    with Session(get_engine()) as db:
        bob = db.exec(select(User).where(User.username == "bob")).one()
        bob.email = "bob@manner.de"
        db.add(bob)
        db.commit()
    assert client.post(f"/api/meetings/{mid}/email").status_code == 204
    ((rcpts, _msg),) = smtp.messages
    assert rcpts == ["bob@manner.de"]


def test_email_endpoint_errors(client, monkeypatch, fake_pdf):
    login(client)
    mid = meeting_with_summary()
    url = f"/api/meetings/{mid}/email"

    def code() -> str:
        return client.post(url).json()["detail"]["code"]

    assert code() == "mail_disabled"  # no SMTP_HOST
    settings = get_settings()
    monkeypatch.setattr(settings, "smtp_host", "127.0.0.1")
    assert code() == "no_email"
    set_user(email="alice@manner.de")
    monkeypatch.setattr(settings, "smtp_port", free_port())  # nobody listens there
    monkeypatch.setattr(settings, "smtp_starttls", False)
    r = client.post(url)
    assert (r.status_code, r.json()["detail"]["code"]) == (502, "mail_failed")


async def run_next() -> None:
    await worker.run_job(worker.claim())


def queue_email(mid: str) -> None:
    with Session(get_engine()) as db:
        db.add(Job(meeting_id=mid, kind=JobKind.email))
        db.commit()


async def test_email_job_sends_mail(client, smtp):
    login(client)
    set_user(email="alice@manner.de", email_summary=True)
    mid = meeting_with_summary()
    queue_email(mid)
    await run_next()
    assert len(smtp.messages) == 1
    with Session(get_engine()) as db:
        assert db.exec(select(Job)).one().status == JobStatus.done


async def test_failed_mail_never_touches_the_meeting(client, monkeypatch):
    login(client)
    mid = meeting_with_summary()
    with Session(get_engine()) as db:
        m = db.get(Meeting, mid)
        m.status = MeetingStatus.done
        db.add(m)
        db.commit()
    queue_email(mid)

    async def boom(_mid: str) -> None:
        raise mail.MailError("mail_failed", "x", 502)

    monkeypatch.setattr(mail, "send_summary", boom)
    await run_next()
    with Session(get_engine()) as db:
        assert db.get(Meeting, mid).status == MeetingStatus.done
        job = db.exec(select(Job)).one()
        assert (job.status, job.attempts) == (JobStatus.queued, 1)  # retried later


async def test_email_job_without_address_is_skipped(client, monkeypatch):
    login(client)
    mid = meeting_with_summary()
    monkeypatch.setattr(get_settings(), "smtp_host", "127.0.0.1")
    queue_email(mid)
    await run_next()
    with Session(get_engine()) as db:
        assert db.exec(select(Job)).one().status == JobStatus.done


def test_subject_cannot_be_split_into_header_lines(client):
    login(client)
    mid = meeting_with_summary()
    with Session(get_engine()) as db:
        m = db.get(Meeting, mid)
        m.title = "Evil\r\nBcc: x@y.z"
        db.add(m)
        db.commit()
    report = pdf.load_report(mid)
    msg = mail.build_message(report, "a@b.de", b"%PDF")
    assert "\n" not in msg["Subject"] and msg["Bcc"] is None
    assert Path(pdf.file_name(report)).suffix == ".pdf"


def test_dates_follow_the_configured_timezone(monkeypatch):
    from datetime import UTC, datetime

    moment = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
    assert pdf.format_date(moment) == "15.01.2026, 13:00 Uhr"  # Europe/Berlin, winter
    monkeypatch.setattr(get_settings(), "timezone", "UTC")
    assert pdf.format_date(moment) == "15.01.2026, 12:00 Uhr"
