"""Structured error responses + FastAPI exception handlers.

Every error returned by the API has the shape::

    { "error": "human readable", "code": "MACHINE_CODE", "request_id": "..." }
"""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.responses import JSONResponse

from ragcore.logging import get_logger

log = get_logger(__name__)


class RagError(Exception):
    """Base class for domain errors. Maps to a stable code + status."""

    code: str = "INTERNAL"
    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR

    def __init__(self, message: str, *, code: str | None = None, status_code: int | None = None):
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code


class NotFoundError(RagError):
    code = "NOT_FOUND"
    status_code = status.HTTP_404_NOT_FOUND


class AuthError(RagError):
    code = "UNAUTHORIZED"
    status_code = status.HTTP_401_UNAUTHORIZED


class RateLimitError(RagError):
    code = "RATE_LIMITED"
    status_code = status.HTTP_429_TOO_MANY_REQUESTS


class RetrievalError(RagError):
    code = "RETRIEVAL_FAILED"
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE


class GenerationError(RagError):
    code = "GENERATION_FAILED"
    status_code = status.HTTP_502_BAD_GATEWAY


class InsufficientContext(RagError):
    """Refusal-class error: retrieval found nothing strong enough to answer."""

    code = "INSUFFICIENT_CONTEXT"
    status_code = status.HTTP_200_OK  # logical 200 — caller still gets a response shape


def _payload(message: str, code: str, request_id: str | None) -> dict[str, str | None]:
    return {"error": message, "code": code, "request_id": request_id}


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(RagError)
    async def _rag_error(request: Request, exc: RagError) -> JSONResponse:
        rid = getattr(request.state, "request_id", None)
        log.warning("rag_error", code=exc.code, message=exc.message, request_id=rid)
        return JSONResponse(
            status_code=exc.status_code,
            content=_payload(exc.message, exc.code, rid),
        )

    @app.exception_handler(HTTPException)
    async def _http_exc(request: Request, exc: HTTPException) -> JSONResponse:
        rid = getattr(request.state, "request_id", None)
        return JSONResponse(
            status_code=exc.status_code,
            content=_payload(str(exc.detail), f"HTTP_{exc.status_code}", rid),
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        rid = getattr(request.state, "request_id", None)
        log.exception("unhandled_error", request_id=rid)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_payload("Internal server error", "INTERNAL", rid),
        )
