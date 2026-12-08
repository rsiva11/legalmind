"""Centralized domain exceptions and safe FastAPI exception handlers."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.observability.tracing import get_current_trace_id

logger = logging.getLogger(__name__)


class LegalMindError(Exception):
    """Base application error with a safe, client-facing message."""

    def __init__(self, message: str, *, status_code: int = 400, code: str = "app_error") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class NotFoundError(LegalMindError):
    def __init__(self, message: str = "Resource not found") -> None:
        super().__init__(message, status_code=404, code="not_found")


class ConflictError(LegalMindError):
    def __init__(self, message: str = "Resource conflict") -> None:
        super().__init__(message, status_code=409, code="conflict")


class ForbiddenError(LegalMindError):
    def __init__(self, message: str = "Insufficient permissions") -> None:
        super().__init__(message, status_code=403, code="forbidden")


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(LegalMindError)
    async def handle_domain_error(request: Request, exc: LegalMindError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message, "code": exc.code, "trace_id": get_current_trace_id()},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        # Log only exception type at ERROR level to avoid leaking sensitive contract/PII text
        logger.error("Unhandled exception on %s %s: %s", request.method, request.url.path, type(exc).__name__)
        logger.debug("Unhandled exception details", exc_info=True)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error", "trace_id": get_current_trace_id()},
        )