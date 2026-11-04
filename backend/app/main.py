"""App factory: /api router, optional static frontend with SPA fallback."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.responses import FileResponse

from app.config import get_settings
from app.db import run_migrations
from app.logging_setup import setup_logging

STATIC_DIR = Path(__file__).parent / "static"

api = APIRouter(prefix="/api")


@api.get("/health", summary="Liveness check", tags=["system"])
async def health() -> dict[str, str]:
    return {"status": "ok"}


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
    yield


def create_app(static_dir: Path = STATIC_DIR) -> FastAPI:
    settings = get_settings()
    setup_logging(settings.log_level)
    app = FastAPI(title="Murmur", openapi_url="/openapi.json", docs_url="/docs", lifespan=lifespan)
    app.include_router(api)
    if (static_dir / "index.html").is_file():
        _mount_spa(app, static_dir)
    logging.getLogger(__name__).info("Murmur started (auth_mode=%s)", settings.auth_mode)
    return app


app = create_app()
