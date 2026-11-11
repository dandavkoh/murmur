"""Share a meeting read-only with other AD users, list and revoke shares (architecture.md §8.2)."""

from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from app import auth
from app.config import get_settings
from app.deps import CurrentUser, OwnedMeeting, ReadableMeeting, SessionDep
from app.errors import ApiError, error_responses
from app.models import MeetingShare, User

router = APIRouter(prefix="/meetings", tags=["shares"])


class ShareCreate(BaseModel):
    username: str = Field(
        min_length=1,
        max_length=256,
        description="AD account name (sAMAccountName), e.g. `username` from `/directory/search`",
        examples=["jdoe"],
    )


class ShareOut(BaseModel):
    username: str
    display_name: str
    created_at: datetime


def _require_sharing() -> None:
    if not get_settings().sharing_enabled:
        raise ApiError("sharing_disabled", "Das Teilen von Meetings ist nicht aktiviert.", 409)


def _shares(db: Session, meeting_id: str) -> list[ShareOut]:
    rows = db.exec(
        select(MeetingShare, User)
        .join(User, col(User.id) == col(MeetingShare.user_id))
        .where(MeetingShare.meeting_id == meeting_id)
        .order_by(col(MeetingShare.created_at))
    )
    return [
        ShareOut(username=u.username, display_name=u.display_name, created_at=s.created_at)
        for s, u in rows
    ]


@router.get(
    "/{meeting_id}/shares",
    summary="List who a meeting is shared with (owner only)",
    description="Errors: 409 `sharing_disabled` (`SHARING_ENABLED=false`).",
    response_model=list[ShareOut],
    responses=error_responses(401, 404, 409),
)
def list_shares(meeting: OwnedMeeting, db: SessionDep) -> list[ShareOut]:
    _require_sharing()
    return _shares(db, meeting.id)


@router.post(
    "/{meeting_id}/shares",
    summary="Share a meeting read-only with an AD user (owner only)",
    description="Any active AD account works, also one that has never logged in to Murmur. "
    "The user may read the meeting, transcript, speakers, protocol, PDF and audio and mail the "
    "protocol to themselves, but changes nothing. Idempotent: sharing twice keeps one share. "
    "Errors: 404 `user_not_found`, 409 `sharing_disabled`, 422 `share_with_self`, "
    "503 `directory_unavailable`.",
    response_model=ShareOut,
    status_code=201,
    responses=error_responses(401, 404, 409, 422, 503),
)
def create_share(
    body: ShareCreate, meeting: OwnedMeeting, user: CurrentUser, db: SessionDep
) -> ShareOut:
    _require_sharing()
    identity = auth.find_identity(body.username)
    if identity is None:
        raise ApiError("user_not_found", "Benutzer nicht gefunden.", 404)
    if identity.username == user.username:
        raise ApiError("share_with_self", "Du kannst ein Meeting nicht mit dir selbst teilen.", 422)
    target = auth.upsert_user(db, identity, login=False)
    share = db.get(MeetingShare, (meeting.id, target.id))
    if share is None:
        share = MeetingShare(meeting_id=meeting.id, user_id=target.id)
        db.add(share)
        db.commit()
        db.refresh(share)
    return ShareOut(
        username=target.username, display_name=target.display_name, created_at=share.created_at
    )


@router.delete(
    "/{meeting_id}/shares/{username}",
    summary="Revoke a share",
    description="The owner can revoke any share; a user it is shared with can only remove "
    "themselves. Errors: 404 `share_not_found`, 409 `sharing_disabled`.",
    status_code=204,
    responses=error_responses(401, 404, 409),
)
def delete_share(
    username: str, meeting: ReadableMeeting, user: CurrentUser, db: SessionDep
) -> None:
    _require_sharing()
    username = username.strip().lower()
    not_found = ApiError("share_not_found", "Freigabe nicht gefunden.", 404)
    if meeting.owner_id != user.id and username != user.username:
        raise not_found
    target = db.exec(select(User).where(User.username == username)).first()
    share = db.get(MeetingShare, (meeting.id, target.id)) if target else None
    if share is None:
        raise not_found
    db.delete(share)
    db.commit()
