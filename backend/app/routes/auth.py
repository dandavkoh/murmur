"""POST /auth/login, POST /auth/logout, GET /auth/me."""

import logging

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from app import auth
from app.config import get_settings
from app.deps import CurrentUser, SessionDep
from app.errors import ApiError, error_responses

log = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=256)
    password: str = Field(min_length=1, max_length=1024)


class UserOut(BaseModel):
    username: str
    display_name: str
    email: str | None


@router.post(
    "/login",
    summary="Log in with the Windows account",
    description="Sets the HttpOnly session cookie `murmur_session`. Errors: "
    "`invalid_credentials` (401), `too_many_attempts` (429), `directory_unavailable` (503).",
    response_model=UserOut,
    responses=error_responses(401, 429, 503),
)
def login(body: LoginRequest, request: Request, response: Response, db: SessionDep) -> UserOut:
    name = body.username.strip().lower()
    auth.login_throttle.check(name)
    try:
        identity = auth.authenticate(name, body.password)
    except ApiError as exc:
        if exc.code == "invalid_credentials":
            auth.login_throttle.failure(name)
            log.warning("Login failed for user %r", name[:64])
        raise
    auth.login_throttle.success(name)
    user = auth.upsert_user(db, identity)
    log.info("Login ok for user %s", user.username)
    response.set_cookie(
        auth.SESSION_COOKIE,
        auth.create_session_token(user.username),
        max_age=get_settings().session_max_age_hours * 3600,
        httponly=True,
        # Only dev mode may drop Secure, only on localhost (the Host header is client-controlled).
        secure=get_settings().auth_mode != "dev" or request.url.hostname not in LOCAL_HOSTS,
        samesite="lax",
    )
    return UserOut.model_validate(user, from_attributes=True)


@router.post("/logout", summary="Log out (clears the session cookie)", status_code=204)
def logout(response: Response) -> None:
    response.delete_cookie(auth.SESSION_COOKIE)


@router.get(
    "/me",
    summary="Current user (cookie or Bearer token)",
    response_model=UserOut,
    responses=error_responses(401),
)
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user, from_attributes=True)
