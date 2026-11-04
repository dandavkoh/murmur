"""GET/PATCH /me/settings and API-token management under /me/tokens."""

from datetime import datetime, timedelta

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlmodel import select

from app import auth
from app.config import get_settings
from app.deps import CurrentUser, SessionDep
from app.errors import ApiError, error_responses
from app.models import ApiToken, utcnow

router = APIRouter(prefix="/me", tags=["me"])


class SettingsOut(BaseModel):
    email_summary: bool


class SettingsPatch(BaseModel):
    email_summary: bool | None = None


class TokenCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100, examples=["Besprechungsraum 2"])
    expires_in_days: int | None = Field(
        default=None, ge=1, description="Default and maximum: API_TOKEN_MAX_DAYS"
    )


class TokenOut(BaseModel):
    id: int
    name: str
    prefix: str
    created_at: datetime
    expires_at: datetime
    last_used_at: datetime | None


class TokenCreated(TokenOut):
    token: str = Field(description="Plaintext token; shown only in this response")


@router.get("/settings", summary="Own settings", response_model=SettingsOut,
            responses=error_responses(401))  # fmt: skip
def get_my_settings(user: CurrentUser) -> SettingsOut:
    return SettingsOut(email_summary=user.email_summary)


@router.patch("/settings", summary="Change own settings", response_model=SettingsOut,
              responses=error_responses(401))  # fmt: skip
def patch_my_settings(body: SettingsPatch, user: CurrentUser, db: SessionDep) -> SettingsOut:
    if body.email_summary is not None:
        user.email_summary = body.email_summary
        db.add(user)
        db.commit()
    return SettingsOut(email_summary=user.email_summary)


@router.get("/tokens", summary="List own API tokens", response_model=list[TokenOut],
            responses=error_responses(401))  # fmt: skip
def list_tokens(user: CurrentUser, db: SessionDep) -> list[ApiToken]:
    stmt = select(ApiToken).where(ApiToken.user_id == user.id).order_by(ApiToken.created_at.desc())
    return list(db.exec(stmt))


@router.post(
    "/tokens",
    summary="Create an API token",
    description="The plaintext token is returned exactly once; only its hash is stored.",
    response_model=TokenCreated,
    status_code=201,
    responses=error_responses(401, 422),
)
def create_token(body: TokenCreate, user: CurrentUser, db: SessionDep) -> TokenCreated:
    max_days = get_settings().api_token_max_days
    days = body.expires_in_days or max_days
    if days > max_days:
        raise ApiError(
            "invalid_expiry", f"Die Laufzeit darf höchstens {max_days} Tage betragen.", 422
        )
    token = auth.new_api_token()
    row = ApiToken(
        user_id=user.id,
        name=body.name.strip(),
        token_hash=auth.hash_api_token(token),
        prefix=token[: auth.TOKEN_DISPLAY_PREFIX_LEN],
        expires_at=utcnow() + timedelta(days=days),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return TokenCreated(**row.model_dump(exclude={"user_id", "token_hash"}), token=token)


@router.delete("/tokens/{token_id}", summary="Revoke an API token", status_code=204,
               responses=error_responses(401, 404))  # fmt: skip
def revoke_token(token_id: int, user: CurrentUser, db: SessionDep) -> None:
    row = db.get(ApiToken, token_id)
    if row is None or row.user_id != user.id:
        raise ApiError("token_not_found", "Token nicht gefunden.", 404)
    db.delete(row)
    db.commit()
