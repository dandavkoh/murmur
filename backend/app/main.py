"""App factory: /api router, optional static frontend with SPA fallback."""

import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app import live
from app.config import get_settings
from app.db import run_migrations
from app.errors import install_error_handlers
from app.logging_setup import setup_logging
from app.retention import running_retention
from app.routes import auth as auth_routes
from app.routes import directory as directory_routes
from app.routes import me as me_routes
from app.routes import meetings as meetings_routes
from app.routes import shares as shares_routes
from app.routes import speakers as speakers_routes
from app.routes import summary as summary_routes
from app.routes import system as system_routes
from app.worker import running_workers

STATIC_DIR = Path(__file__).parent / "static"
IMMUTABLE_CACHE = {"Cache-Control": "public, max-age=31536000, immutable"}
REVALIDATE_CACHE = {"Cache-Control": "no-cache"}
MAX_JSON_BODY_BYTES = 1024 * 1024  # everything except audio chunk PUTs is small JSON
CHUNK_PATH = re.compile(r"^/api/meetings/[^/]+/parts/\d+/chunks/\d+$")

API_DESCRIPTION = """Meeting minutes from audio: record or upload, then get the transcript,
speakers and a fact-based protocol.

**Authentication:** `Authorization: Bearer mur_...` (personal token from `POST /me/tokens`) or the
session cookie from `POST /auth/login`. Both are equivalent; a token acts as its owner.

**Errors** always look like `{"detail": {"code": "meeting_not_found", "message": "..."}}`:
`code` is stable and meant for machines, `message` is German text for people. Foreign meetings
are reported as 404, never 403. Meetings shared with the caller (`role: viewer`) are readable,
but every changing route answers 404 for them.
"""

TAGS = [
    {"name": "auth", "description": "Login with the Windows account (session cookie)."},
    {"name": "me", "description": "Own settings and personal API tokens."},
    {"name": "meetings", "description": "Create meetings, chunked audio ingest, status, audio."},
    {"name": "speakers", "description": "Speaker labels, name suggestions and assignment."},
    {"name": "summary", "description": "Protocol versions, PDF export and e-mail delivery."},
    {"name": "shares", "description": "Share meetings read-only with other users, revoke shares."},
    {"name": "directory", "description": "Active Directory name search (speakers, sharing)."},
    {"name": "system", "description": "Health check and public feature flags."},
]

api = APIRouter(prefix="/api")


for _router in (
    auth_routes.router,
    me_routes.router,
    meetings_routes.router,
    speakers_routes.router,
    summary_routes.router,
    shares_routes.router,
    directory_routes.router,
    system_routes.router,
):
    api.include_router(_router)


def _mount_spa(app: FastAPI, static_dir: Path) -> None:
    root = static_dir.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404)
        candidate = (root / path).resolve()
        if candidate.is_file() and candidate.is_relative_to(root):
            # Vite puts a content hash in every file under assets/; everything else (sw.js,
            # manifest, icons) must be revalidated so a new release is picked up.
            cache = IMMUTABLE_CACHE if path.startswith("assets/") else REVALIDATE_CACHE
            return FileResponse(candidate, headers=cache)
        return FileResponse(root / "index.html", headers=REVALIDATE_CACHE)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    run_migrations()
    async with running_workers(), live.running_live(), running_retention():
        yield


class _LimitJsonBodies:
    """413 for requests other than audio chunk PUTs whose body exceeds MAX_JSON_BODY_BYTES.

    Bodies without Content-Length (chunked transfer encoding) are refused on these paths, so the
    announced length is the real one (the server rejects a body that differs from it).
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and not (
            scope["method"] == "PUT" and CHUNK_PATH.match(scope["path"])
        ):
            headers = dict(scope["headers"])
            try:
                length = int(headers.get(b"content-length", 0))
            except ValueError:
                length = MAX_JSON_BODY_BYTES + 1
            if length > MAX_JSON_BODY_BYTES or b"transfer-encoding" in headers:
                response = JSONResponse(
                    {"detail": {"code": "body_too_large", "message": "Die Anfrage ist zu groß."}},
                    status_code=413,
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


def create_app(static_dir: Path = STATIC_DIR) -> FastAPI:
    settings = get_settings()
    setup_logging(settings.log_level)
    app = FastAPI(
        title="Murmur",
        version="0.0.2",
        description=API_DESCRIPTION,
        openapi_tags=TAGS,
        openapi_url="/openapi.json",
        docs_url="/docs",
        lifespan=lifespan,
    )
    app.add_middleware(_LimitJsonBodies)
    install_error_handlers(app)
    app.include_router(api)
    if settings.auth_mode == "dev":
        logging.getLogger(__name__).warning(
            "!!! AUTH_MODE=dev: logins are checked against DEV_USERS, NOT Active Directory. "
            "Never use this in production !!!"
        )
    if settings.auth_mode == "ldap" and not settings.ldap_use_tls:
        logging.getLogger(__name__).warning(
            "LDAP_USE_TLS=false: AD passwords cross the network in plain text. "
            "Use LDAPS (port 636) or StartTLS unless the AD link is a trusted segment."
        )
    if (static_dir / "index.html").is_file():
        _mount_spa(app, static_dir)
    logging.getLogger(__name__).info("Murmur started (auth_mode=%s)", settings.auth_mode)
    return app


app = create_app()
