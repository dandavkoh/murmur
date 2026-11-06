"""murmur-asr: GET /health, POST /v1/transcribe, WS /v1/live (docs/roadmap-asr.md, "API")."""

import asyncio
import hmac
import json
import logging
import os
import tempfile
from collections.abc import AsyncIterator, Callable
from contextlib import aclosing, asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app import live, transcribe
from app.config import Settings, get_settings

log = logging.getLogger("app")
bearer = HTTPBearer(auto_error=False)


class Health(BaseModel):
    status: str = "ok"
    ready: bool
    model: str
    max_speakers: int


def load_models(settings: Settings) -> Any:
    from app.models import Models  # torch & co. only where the gpu group is installed

    return Models(settings)


def create_app(loader: Callable[[Settings], Any] = load_models) -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(message)s")

    async def load(app: FastAPI) -> None:
        try:
            app.state.models = await asyncio.to_thread(loader, settings)
            log.info("models ready (%s)", settings.asr_model)
        except Exception:
            log.exception("loading models failed; /health stays ready=false")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.models = None
        loading = asyncio.create_task(load(app))
        yield
        loading.cancel()

    def authorize(
        creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> None:
        key = settings.asr_api_key
        if key is None:
            return
        given = creds.credentials if creds else ""
        if not hmac.compare_digest(given.encode(), key.get_secret_value().encode()):
            raise HTTPException(401, "invalid or missing bearer token")

    app = FastAPI(
        title="murmur-asr",
        summary="Transcription with speakers for Murmur (internal API)",
        lifespan=lifespan,
        dependencies=[Depends(authorize)],
    )

    @app.get("/health", summary="Liveness and model readiness")
    async def health() -> Health:
        return Health(
            ready=app.state.models is not None,
            model=settings.asr_model,
            max_speakers=settings.asr_max_speakers,
        )

    @app.post(
        "/v1/transcribe",
        summary="Transcribe an audio file with speakers",
        description=(
            "Body: the audio file as a stream (anything ffmpeg reads). Response: NDJSON, one event "
            "per line: `progress` (stage queued|transcribe|diarize), then `result` or `error`. "
            "Closing the connection cancels the job."
        ),
        response_class=StreamingResponse,
        responses={
            200: {"content": {"application/x-ndjson": {}}},
            400: {"description": "Audio cannot be decoded or is empty"},
            401: {"description": "Bearer token required"},
            422: {"description": "Unknown language"},
            503: {"description": "Models are still loading"},
        },
    )
    async def transcribe_file(
        request: Request,
        language: Annotated[str, Query(description="`auto` or a Whisper language code")] = "auto",
    ) -> StreamingResponse:
        models = app.state.models
        if models is None:
            raise HTTPException(503, "models are still loading")
        if language != "auto" and language not in models.languages:
            raise HTTPException(422, f"unknown language: {language}")
        fd, name = tempfile.mkstemp(prefix="murmur-asr-")
        path = Path(name)
        try:
            with os.fdopen(fd, "wb") as f:  # noqa: ASYNC230 - small local writes
                async for chunk in request.stream():
                    f.write(chunk)
            audio = await transcribe.decode(path)
        except transcribe.DecodeError as e:
            raise HTTPException(400, f"cannot decode audio: {e}") from e
        finally:
            # the audio lives on in memory only, for the duration of the job
            await asyncio.to_thread(path.unlink, missing_ok=True)
        if not len(audio):
            raise HTTPException(400, "no audio")
        log.info("job: %.0f s audio, language=%s", len(audio) / transcribe.RATE, language)

        async def lines() -> AsyncIterator[str]:
            job = transcribe.run(models, audio, language, settings.asr_max_speakers)
            async with aclosing(job):  # disconnect closes lines() -> closes job -> cancels it
                async for event in job:
                    yield json.dumps(event, ensure_ascii=False) + "\n"

        return StreamingResponse(lines(), media_type="application/x-ndjson")

    @app.websocket("/v1/live")
    async def live_preview(ws: WebSocket, language: str = "auto") -> None:
        """Binary messages: one continuous audio stream (WebM/Opus, header in the first one),
        an empty message ends it. Text messages: update ... then done, or error."""
        await live.serve(ws, app.state.models, language, settings.asr_max_speakers)

    return app


app = create_app()
