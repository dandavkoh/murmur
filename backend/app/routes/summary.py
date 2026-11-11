"""Protocol: read the latest version, request a new one."""

import asyncio
from datetime import datetime

from fastapi import APIRouter
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import update
from sqlmodel import col, select

from app import mail, pdf
from app.deps import CurrentUser, OwnedMeeting, ReadableMeeting, SessionDep
from app.errors import ApiError, error_responses
from app.events import broadcaster
from app.models import Job, JobKind, Meeting, MeetingStatus, Summary
from app.routes.meetings import MeetingOut, status_payload
from app.summarize import SummaryContent

router = APIRouter(prefix="/meetings", tags=["summary"])


class SummaryOut(BaseModel):
    version: int
    model: str
    created_at: datetime
    content: SummaryContent


@router.get(
    "/{meeting_id}/summary",
    summary="Latest protocol version",
    description="Speakers appear as `@A`, `@B`; replace them with the names from `/speakers`. "
    "Every entry carries `refs` (segment IDs `S0042` = `segment.idx` 42 of the transcript).",
    response_model=SummaryOut,
    responses=error_responses(401, 404),
)
def get_summary(meeting: ReadableMeeting, db: SessionDep) -> Summary:
    latest = db.exec(
        select(Summary)
        .where(Summary.meeting_id == meeting.id)
        .order_by(col(Summary.version).desc())
    ).first()
    if latest is None:
        raise ApiError("summary_not_found", "Es gibt noch kein Protokoll.", 404)
    return latest


@router.post(
    "/{meeting_id}/summary/regenerate",
    summary="Generate a new protocol version",
    description="Queues a `summarize` job; the finished result is a new version, older ones "
    "are kept. Only valid when `status` is `done` (else 409 `not_done`).",
    response_model=MeetingOut,
    status_code=202,
    responses=error_responses(401, 404, 409),
)
def regenerate_summary(meeting: OwnedMeeting, db: SessionDep) -> Meeting:
    # compare-and-set: of two concurrent requests only one wins (no duplicate jobs)
    won = db.execute(
        update(Meeting)
        .where(Meeting.id == meeting.id, Meeting.status == MeetingStatus.done)  # type: ignore[arg-type]
        .values(
            status=MeetingStatus.summarizing,
            progress=0.0,
            status_detail="In der Warteschlange",
            error=None,
        )
    )
    if won.rowcount != 1:  # type: ignore[attr-defined]
        db.rollback()
        raise ApiError(
            "not_done",
            "Das Protokoll kann erst nach Abschluss der Verarbeitung neu erstellt werden.",
            409,
        )
    db.add(Job(meeting_id=meeting.id, kind=JobKind.summarize))
    db.commit()
    db.refresh(meeting)
    broadcaster.publish(meeting.id, "status", status_payload(meeting))
    return meeting


@router.get(
    "/{meeting_id}/summary.pdf",
    summary="Latest protocol as PDF",
    description="Rendered from the latest version with the current speaker names; cached.",
    response_class=FileResponse,
    responses={200: {"content": {"application/pdf": {}}}, **error_responses(401, 404)},
)
async def get_summary_pdf(meeting: ReadableMeeting) -> FileResponse:
    report = await asyncio.to_thread(pdf.load_report, meeting.id)
    if report is None:
        raise ApiError("summary_not_found", "Es gibt noch kein Protokoll.", 404)
    path = await asyncio.to_thread(pdf.get_pdf, report)
    return FileResponse(path, media_type="application/pdf", filename=pdf.file_name(report))


@router.post(
    "/{meeting_id}/email",
    summary="Send the protocol by mail",
    description="Sends the latest protocol (HTML + PDF) to the caller's AD mail address, right "
    "now. Errors: 409 `mail_disabled` (no `SMTP_HOST`), 409 `no_email` (no address on the "
    "account), 404 `summary_not_found`, 502 `mail_failed`.",
    status_code=204,
    responses=error_responses(401, 404, 409, 502),
)
async def send_summary_mail(meeting: ReadableMeeting, user: CurrentUser) -> None:
    try:
        await mail.send_summary(meeting.id, user.id)
    except mail.MailError as exc:
        raise ApiError(exc.code, exc.message, exc.status) from exc
