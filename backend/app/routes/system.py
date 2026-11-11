"""GET /config (public feature flags) and GET /health (liveness, `?deep=1` checks dependencies)."""

import asyncio
from collections.abc import Awaitable
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import text

from app import asr
from app.config import get_settings
from app.db import get_engine

router = APIRouter(tags=["system"])

DEEP_CHECK_TIMEOUT_S = 3.0


class ConfigOut(BaseModel):
    mail_enabled: bool = Field(description="True if SMTP is configured (PDF can be e-mailed)")
    max_upload_mb: int = Field(description="Maximum audio size per meeting in MB")
    sharing_enabled: bool = Field(description="True if meetings can be shared with other users")
    audio_retention_days: int = Field(
        description="Audio of finished meetings is deleted after this many days; 0 = kept forever"
    )


class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    checks: dict[str, Literal["ok", "error"]] | None = Field(
        default=None, description="Only with `?deep=1`: `db`, `asr`, `llm`"
    )


@router.get("/config", summary="Public feature flags", response_model=ConfigOut)
def get_config() -> ConfigOut:
    settings = get_settings()
    return ConfigOut(
        mail_enabled=bool(settings.smtp_host),
        max_upload_mb=settings.max_upload_mb,
        sharing_enabled=settings.sharing_enabled,
        audio_retention_days=settings.audio_retention_days,
    )


def _check_db() -> None:
    with get_engine().connect() as conn:
        conn.execute(text("SELECT 1"))


async def _check_http(url: str) -> None:
    """Reachable = any answer below 500 (e.g. a keyless /v1/models)."""
    async with httpx.AsyncClient(timeout=DEEP_CHECK_TIMEOUT_S) as client:
        response = await client.get(url)
    if response.status_code >= 500:
        raise httpx.HTTPStatusError("server error", request=response.request, response=response)


async def _check_asr(url: str) -> None:
    """murmur-asr answers /health while its models load; only `ready` means it can transcribe."""
    async with httpx.AsyncClient(timeout=DEEP_CHECK_TIMEOUT_S, headers=asr.auth_headers()) as c:
        response = await c.get(url.rstrip("/") + "/health")
    response.raise_for_status()
    if response.json().get("ready") is not True:
        raise RuntimeError("murmur-asr models not ready")


async def _run(check: Awaitable[object]) -> Literal["ok", "error"]:
    try:
        await asyncio.wait_for(check, timeout=DEEP_CHECK_TIMEOUT_S + 1)
    except Exception:
        return "error"
    return "ok"


@router.get(
    "/health",
    summary="Liveness check",
    description="Always `ok` while the process runs. With `deep=1` also checks the database, "
    "murmur-asr and the LLM server (3 s timeout each); answers 503 `degraded` if one fails.",
    response_model=HealthOut,
    response_model_exclude_none=True,
    responses={503: {"model": HealthOut, "description": "A dependency is unreachable"}},
)
async def health(deep: Annotated[int, Query(ge=0, le=1, description="1 = check dependencies")] = 0):  # noqa: ANN201
    if not deep:
        return HealthOut(status="ok")
    s = get_settings()
    names = ("db", "asr", "llm")
    results = await asyncio.gather(
        _run(asyncio.to_thread(_check_db)),
        _run(_check_asr(s.asr_base_url)),
        _run(_check_http(s.llm_api_base.rstrip("/") + "/models")),
    )
    checks = dict(zip(names, results, strict=True))
    ok = all(v == "ok" for v in checks.values())
    body = HealthOut(status="ok" if ok else "degraded", checks=checks)
    return body if ok else JSONResponse(body.model_dump(), status_code=503)
