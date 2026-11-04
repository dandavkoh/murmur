"""GET /config: public feature flags (no login needed, e.g. for the login page)."""

from fastapi import APIRouter
from pydantic import BaseModel

from app.config import get_settings

router = APIRouter(tags=["system"])


class ConfigOut(BaseModel):
    mail_enabled: bool
    max_upload_mb: int


@router.get("/config", summary="Public feature flags", response_model=ConfigOut)
def get_config() -> ConfigOut:
    settings = get_settings()
    return ConfigOut(mail_enabled=bool(settings.smtp_host), max_upload_mb=settings.max_upload_mb)
