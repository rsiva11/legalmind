"""HTTP security headers and request ID middleware."""

from __future__ import annotations

import uuid

from fastapi import FastAPI, Request


def register_security_middleware(app: FastAPI) -> None:
    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex
        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/") or request.url.path in {
            "/metrics", "/health", "/health/details",
        }:
            response.headers.setdefault("Cache-Control", "no-store")
        return response