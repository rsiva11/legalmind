"""LegalMind enterprise application entry point."""

import time

from fastapi import Depends, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    generate_latest,
)

from app.api.router import build_api_router
from app.api.v1 import health
from app.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.lifespan import (
    lifespan,
    validate_user_roles as validate_user_roles,
)
from app.core.logging import setup_logging
from app.core.middleware import register_security_middleware
from app.observability.metrics import record_request
from app.observability.scrape_auth import require_scrape_token
from app.observability.tracing import (
    get_current_trace_id,
    trace_async_span,
)


setup_logging()


def register_observability_middleware(
    application: FastAPI,
) -> None:
    """Register HTTP tracing and request metrics."""

    @application.middleware("http")
    async def observability_middleware(
        request: Request,
        call_next,
    ):
        if request.url.path == "/metrics":
            return await call_next(request)

        start = time.perf_counter()

        status_code = 500

        async with trace_async_span(
            f"HTTP {request.method}",
            attributes={
                "http.method": request.method,
            },
        ) as span:
            trace_id = get_current_trace_id()

            try:
                response = await call_next(request)

                status_code = response.status_code

                span.set_attribute(
                    "http.status_code",
                    status_code,
                )

                if trace_id:
                    response.headers["X-Trace-Id"] = trace_id

                return response

            finally:
                latency_ms = (
                    time.perf_counter() - start
                ) * 1000

                route = request.scope.get("route")

                route_path = getattr(
                    route,
                    "path",
                    "unmatched",
                )

                span.set_attribute(
                    "http.route",
                    route_path,
                )

                span.update_name(
                    f"HTTP {request.method} {route_path}",
                )

                span.set_attribute(
                    "http.status_code",
                    status_code,
                )

                record_request(
                    endpoint=route_path,
                    method=request.method,
                    status_code=status_code,
                    latency_ms=latency_ms,
                )


def register_metrics_endpoint(
    application: FastAPI,
) -> None:
    """Register the Prometheus metrics endpoint."""

    settings = get_settings()

    if not settings.otel_prometheus_enabled:
        return

    @application.get(
        "/metrics",
        include_in_schema=False,
        dependencies=[Depends(require_scrape_token)],
    )
    async def prometheus_metrics() -> Response:
        return Response(
            content=generate_latest(),
            media_type=CONTENT_TYPE_LATEST,
            headers={
                "Cache-Control": "no-store",
            },
        )


def create_app() -> FastAPI:
    """Construct and configure the LegalMind application."""

    settings = get_settings()

    application = FastAPI(
        title=settings.app_name,
        description=(
            "Multi-Agent Contract Intelligence "
            "& Compliance System"
        ),
        version="0.1.0",
        # Keep interactive documentation available for host development only.
        docs_url="/docs" if settings.app_env == "development" else None,
        redoc_url="/redoc" if settings.app_env == "development" else None,
        openapi_url="/openapi.json" if settings.app_env == "development" else None,
        lifespan=lifespan,
    )

    application.state.ready = False

    # ---------------------------------------------------------
    # 1. Register centralized exception handling.
    # ---------------------------------------------------------

    register_exception_handlers(
        application,
    )

    # ---------------------------------------------------------
    # 2. Register application security middleware.
    # ---------------------------------------------------------

    register_security_middleware(
        application,
    )

    # ---------------------------------------------------------
    # 3. Register HTTP observability middleware.
    # ---------------------------------------------------------

    register_observability_middleware(
        application,
    )

    # ---------------------------------------------------------
    # 4. Register cross-origin resource sharing.
    # ---------------------------------------------------------

    application.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[
            "X-Trace-Id",
            "X-Request-Id",
            "Content-Disposition",
        ],
    )

    # ---------------------------------------------------------
    # 5. Register system health endpoints.
    # ---------------------------------------------------------

    application.include_router(
        health.router,
    )

    # ---------------------------------------------------------
    # 6. Register versioned business API endpoints.
    # ---------------------------------------------------------

    application.include_router(
        build_api_router(
            dev_endpoints=settings.development_access_enabled,
        ),
    )

    # ---------------------------------------------------------
    # 7. Register operational metrics.
    # ---------------------------------------------------------

    register_metrics_endpoint(
        application,
    )

    return application


app = create_app()