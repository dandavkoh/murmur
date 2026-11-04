"""App factory: /api router, optional static frontend with SPA fallback."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.responses import FileResponse

from app import live
from app.config import get_settings
from app.db import run_migrations
from app.errors import install_error_handlers
from app.logging_setup import setup_logging
from app.routes import auth as auth_routes
from app.routes import directory as directory_routes
from app.routes import me as me_routes
from app.routes import meetings as meetings_routes
from app.routes import speakers as speakers_routes
from app.routes import summary as summary_routes
from app.routes import system as system_routes
from app.worker import running_workers

STATIC_DIR = Path(__file__).parent / "static"

api = APIRouter(prefix="/api")


@api.get("/health", summary="Liveness check", tags=["system"])
async def health() -> dict[str, str]:
    return {"status": "ok"}


for _router in (
    auth_routes.router,
    me_routes.router,
    meetings_routes.router,
    speakers_routes.router,
    summary_routes.router,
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
            return FileResponse(candidate)
        return FileResponse(root / "index.html")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    run_migrations()
    async with running_workers(), live.running_live():
        yield


def create_app(static_dir: Path = STATIC_DIR) -> FastAPI:
    settings = get_settings()
    setup_logging(settings.log_level)
    app = FastAPI(title="Murmur", openapi_url="/openapi.json", docs_url="/docs", lifespan=lifespan)
    install_error_handlers(app)
    app.include_router(api)
    if settings.auth_mode == "dev":
        logging.getLogger(__name__).warning(
            "!!! AUTH_MODE=dev: logins are checked against DEV_USERS, NOT Active Directory. "
            "Never use this in production !!!"
        )
    if (static_dir / "index.html").is_file():
        _mount_spa(app, static_dir)
    logging.getLogger(__name__).info("Murmur started (auth_mode=%s)", settings.auth_mode)
    return app


app = create_app()
