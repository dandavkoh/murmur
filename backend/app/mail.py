"""Mail delivery (architecture.md §9): HTML mail with the short version and the PDF attached."""

import asyncio
import logging
from email.message import EmailMessage
from email.utils import parseaddr

import aiosmtplib
from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlmodel import Session

from app import pdf
from app.config import get_settings
from app.db import get_engine
from app.models import Meeting, User

logger = logging.getLogger(__name__)

SMTP_TIMEOUT_S = 30
SMTPS_PORT = 465  # implicit TLS; every other port speaks plain SMTP, upgraded by STARTTLS
_env = Environment(
    loader=FileSystemLoader(pdf.TEMPLATES),
    autoescape=select_autoescape(["html"]),
    trim_blocks=True,
    lstrip_blocks=True,
)


class MailError(Exception):
    """Mail could not be sent. `code` is a stable API error code, `message` is German."""

    def __init__(self, code: str, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def _recipient(meeting_id: str, user_id: int | None) -> str:
    with Session(get_engine()) as db:
        meeting = db.get(Meeting, meeting_id)
        if user_id is None and meeting is not None:
            user_id = meeting.owner_id
        user = db.get(User, user_id) if user_id is not None else None
        address = parseaddr(user.email or "")[1] if user else ""
    if not address:
        raise MailError("no_email", "Für dein Konto ist keine E-Mail-Adresse hinterlegt.")
    return address


def build_message(report: pdf.Report, to: str, pdf_bytes: bytes) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = get_settings().smtp_from
    msg["To"] = to
    msg["Subject"] = f"Protokoll: {' '.join(report.title.split())}"
    text = [f"{report.title}\n{report.date}", report.summary]
    msg.set_content("\n\n".join([*text, "Das vollständige Protokoll hängt als PDF an."]))
    msg.add_alternative(_env.get_template("mail.html").render(r=report), subtype="html")
    msg.add_attachment(
        pdf_bytes, maintype="application", subtype="pdf", filename=pdf.file_name(report)
    )
    return msg


async def send_summary(meeting_id: str, user_id: int | None = None) -> None:
    """Mail the latest protocol to `user_id` (default: the owner). Raises `MailError`."""
    s = get_settings()
    if not s.smtp_host:
        raise MailError("mail_disabled", "Der Mailversand ist nicht eingerichtet.")
    to = await asyncio.to_thread(_recipient, meeting_id, user_id)
    report = await asyncio.to_thread(pdf.load_report, meeting_id)
    if report is None:
        raise MailError("summary_not_found", "Es gibt noch kein Protokoll.", 404)
    pdf_bytes = (await asyncio.to_thread(pdf.get_pdf, report)).read_bytes()
    msg = build_message(report, to, pdf_bytes)
    try:
        await aiosmtplib.send(
            msg,
            hostname=s.smtp_host,
            port=s.smtp_port,
            username=s.smtp_user,
            password=s.smtp_password,
            use_tls=s.smtp_port == SMTPS_PORT,
            start_tls=(s.smtp_starttls and s.smtp_port != SMTPS_PORT) or None,
            timeout=SMTP_TIMEOUT_S,
        )
    except (aiosmtplib.SMTPException, OSError) as exc:
        # type only at ERROR: server replies can echo addresses
        logger.error("Mail for meeting %s failed (%s)", meeting_id, type(exc).__name__)
        logger.debug("Mail failure details", exc_info=True)
        raise MailError("mail_failed", "Die Mail konnte nicht gesendet werden.", 502) from exc
    logger.info("Mailed protocol of meeting %s", meeting_id)
