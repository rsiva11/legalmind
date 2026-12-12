"""Centralized domain exceptions and secure API error handling."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.observability.tracing import get_current_trace_id


logger = logging.getLogger(__name__)


class LegalMindError(Exception):
    """Base application error with a safe client-facing message."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        code: str = "app_error",
    ) -> None:
        super().__init__(message)

        self.message = message
        self.status_code = status_code
        self.code = code


class NotFoundError(LegalMindError):
    """Requested resource does not exist."""

    def __init__(
        self,
        message: str = "Resource not found",
    ) -> None:
        super().__init__(
            message,
            status_code=404,
            code="not_found",
        )


class ConflictError(LegalMindError):
    """Requested operation conflicts with resource state."""

    def __init__(
        self,
        message: str = "Resource conflict",
    ) -> None:
        super().__init__(
            message,
            status_code=409,
            code="conflict",
        )


class ForbiddenError(LegalMindError):
    """Requested operation is not permitted."""

    def __init__(
        self,
        message: str = "Insufficient permissions",
    ) -> None:
        super().__init__(
            message,
            status_code=403,
            code="forbidden",
        )


class ServiceUnavailableError(LegalMindError):
    """Required application service is unavailable."""

    def __init__(
        self,
        message: str = "Service temporarily unavailable",
    ) -> None:
        super().__init__(
            message,
            status_code=503,
            code="service_unavailable",
        )


def _error_headers(
    trace_id: str | None,
) -> dict[str, str]:
    """Construct security headers for error responses."""

    headers = {
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
    }

    if trace_id:
        headers["X-Trace-Id"] = trace_id

    return headers


def register_exception_handlers(
    app: FastAPI,
) -> None:
    """Register centralized application exception handlers."""

    @app.exception_handler(LegalMindError)
    async def handle_domain_error(
        request: Request,
        exc: LegalMindError,
    ) -> JSONResponse:
        trace_id = get_current_trace_id()

        return JSONResponse(
            status_code=exc.status_code,
            content={
                "detail": exc.message,
                "code": exc.code,
                "trace_id": trace_id,
            },
            headers=_error_headers(trace_id),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(
        request: Request,
        exc: Exception,
    ) -> JSONResponse:
        trace_id = get_current_trace_id()

        route = request.scope.get("route")

        route_path = getattr(
            route,
            "path",
            "unmatched",
        )

        logger.error(
            (
                "Unhandled application exception "
                "method=%s route=%s type=%s trace_id=%s"
            ),
            request.method,
            route_path,
            type(exc).__name__,
            trace_id,
        )

        return JSONResponse(
            status_code=500,
            content={
                "detail": "Internal server error",
                "trace_id": trace_id,
            },
            headers=_error_headers(trace_id),
        )