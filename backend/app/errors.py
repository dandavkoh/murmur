"""Uniform error format: {"detail": {"code": "...", "message": "..."}} (architecture.md §4)."""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException


class ApiError(Exception):
    """Raise from anywhere; `code` is a stable snake_case id, `message` German user text."""

    def __init__(
        self, code: str, message: str, status: int = 400, extra: dict[str, Any] | None = None
    ) -> None:
        super().__init__(code)
        self.code = code
        self.message = message
        self.status = status
        self.extra = extra or {}  # machine-readable additions to `detail`, e.g. next_seq


class ErrorDetail(BaseModel):
    code: str
    message: str
    next_seq: int | None = None  # only on 409 chunk_out_of_order


class ErrorResponse(BaseModel):
    detail: ErrorDetail


def error_responses(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """`responses=` entry documenting the uniform error body in OpenAPI."""
    return {s: {"model": ErrorResponse, "description": "Error"} for s in statuses}


def _body(
    code: str, message: str, status: int, extra: dict[str, Any] | None = None
) -> JSONResponse:
    detail = {"code": code, "message": message, **(extra or {})}
    return JSONResponse({"detail": detail}, status_code=status)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_req: Request, exc: ApiError) -> JSONResponse:
        return _body(exc.code, exc.message, exc.status, exc.extra)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_req: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = "not_found" if exc.status_code == 404 else f"http_{exc.status_code}"
        return _body(code, "Anfrage nicht möglich.", exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_req: Request, exc: RequestValidationError) -> JSONResponse:
        fields = ", ".join(".".join(str(p) for p in e["loc"][1:]) or "body" for e in exc.errors())
        return _body("validation_error", f"Ungültige Eingabe: {fields}", 422)
