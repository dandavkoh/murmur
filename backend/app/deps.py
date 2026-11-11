"""Shared dependencies. Routes use ONLY these; none checks how the caller authenticated."""

from datetime import datetime, timedelta
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import APIKeyCookie, HTTPBearer
from sqlmodel import Session, select

from app import auth
from app.config import get_settings
from app.db import get_session
from app.errors import ApiError
from app.models import ApiToken, Meeting, MeetingShare, User, utcnow

LAST_USED_UPDATE_INTERVAL = timedelta(minutes=1)  # avoids a DB write per chunk upload

SessionDep = Annotated[Session, Depends(get_session)]


def _unauthorized(code: str, message: str) -> ApiError:
    return ApiError(code, message, 401)


def _ensure_account_active(db: Session, user: User, now: datetime) -> None:
    """AD check at most every 24h (architecture.md §8.1); caller commits."""
    if user.ad_checked_at is None or now - user.ad_checked_at > auth.AD_RECHECK_INTERVAL:
        if not auth.account_active(user.username):
            raise _unauthorized("account_disabled", "Das Benutzerkonto ist nicht mehr aktiv.")
        user.ad_checked_at = now
        db.add(user)
        db.commit()


def _user_from_token(db: Session, token: str) -> User:
    row = db.exec(select(ApiToken).where(ApiToken.token_hash == auth.hash_api_token(token))).first()
    if row is None:
        raise _unauthorized("token_invalid", "Das API-Token ist ungültig oder widerrufen.")
    now = utcnow()
    if row.expires_at <= now:
        raise _unauthorized("token_expired", "Das API-Token ist abgelaufen.")
    user = db.get(User, row.user_id)
    if user is None:
        raise _unauthorized("token_invalid", "Das API-Token ist ungültig oder widerrufen.")
    _ensure_account_active(db, user, now)
    if row.last_used_at is None or now - row.last_used_at > LAST_USED_UPDATE_INTERVAL:
        row.last_used_at = now
        db.add(row)
    db.commit()
    db.refresh(user)  # commit expires it; callers read attributes
    return user


def _user_from_cookie(db: Session, cookie: str) -> User:
    username = auth.decode_session_token(cookie)
    user = db.exec(select(User).where(User.username == username)).first()
    if user is None:
        raise _unauthorized("session_invalid", "Bitte erneut anmelden.")
    _ensure_account_active(db, user, utcnow())
    return user


# Only here so OpenAPI lists both schemes; the actual check is in `current_user` (auto_error off).
_bearer_scheme = HTTPBearer(
    scheme_name="BearerAuth",
    bearerFormat="mur_<token>",
    description="Personal API token from `POST /me/tokens`: `Authorization: Bearer mur_...`",
    auto_error=False,
)
_cookie_scheme = APIKeyCookie(
    name=auth.SESSION_COOKIE,
    scheme_name="CookieAuth",
    description="Session cookie set by `POST /auth/login` (browsers)",
    auto_error=False,
)


def current_user(
    request: Request,
    db: SessionDep,
    _bearer: Annotated[object, Depends(_bearer_scheme)] = None,
    _cookie: Annotated[object, Depends(_cookie_scheme)] = None,
) -> User:
    """Session cookie OR `Authorization: Bearer mur_...`; 401 otherwise."""
    scheme, _, credentials = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and credentials.strip():
        return _user_from_token(db, credentials.strip())
    cookie = request.cookies.get(auth.SESSION_COOKIE)
    if cookie:
        return _user_from_cookie(db, cookie)
    raise _unauthorized("not_authenticated", "Bitte anmelden.")


CurrentUser = Annotated[User, Depends(current_user)]


def _not_found() -> ApiError:
    return ApiError("meeting_not_found", "Meeting nicht gefunden.", 404)


def owned_meeting(meeting_id: str, user: CurrentUser, db: SessionDep) -> Meeting:
    """The meeting if it belongs to the caller; 404 for foreign AND unknown ids."""
    meeting = db.get(Meeting, meeting_id)
    if meeting is None or meeting.owner_id != user.id:
        raise _not_found()
    return meeting


def is_shared_with(db: Session, meeting_id: str, user_id: int | None) -> bool:
    """Active read access via a share; always False while SHARING_ENABLED is off."""
    return (
        get_settings().sharing_enabled and db.get(MeetingShare, (meeting_id, user_id)) is not None
    )


def readable_meeting(meeting_id: str, user: CurrentUser, db: SessionDep) -> Meeting:
    """The meeting if the caller owns it OR it is shared with them; 404 otherwise.

    Only for read routes: everything that changes a meeting stays on `owned_meeting`.
    """
    meeting = db.get(Meeting, meeting_id)
    if meeting is None:
        raise _not_found()
    if meeting.owner_id != user.id and not is_shared_with(db, meeting.id, user.id):
        raise _not_found()
    return meeting


OwnedMeeting = Annotated[Meeting, Depends(owned_meeting)]
ReadableMeeting = Annotated[Meeting, Depends(readable_meeting)]
