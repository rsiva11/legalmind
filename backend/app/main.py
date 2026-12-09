
"""LegalMind application entry point."""

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    generate_latest,
)

from app.api.router import api_router
from app.api.v1 import health
from app.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import setup_logging
from app.core.middleware import register_security_middleware
from app.core.roles import ADMIN, USER
from app.core.security import configured_keys
from app.database.indexes import ensure_indexes
from app.database.mongodb import (
    close_mongo_connection,
    connect_to_mongo,
    get_database,
)
from app.database.repositories.audit_repository import MongoAuditStore
from app.database.repositories.contract_repository import MongoDocumentStore
from app.database.repositories.job_repository import MongoJobStore
from app.database.repositories.review_repository import MongoReviewStore
from app.database.repositories.user_repository import MongoUserStore
from app.human_review.approval_service import ApprovalService
from app.human_review.escalation import EscalationService
from app.human_review.review_service import ReviewService
from app.knowledge.knowledge_store import MongoKnowledgeBackend
from app.observability.metrics import record_request
from app.observability.opentelemetry import (
    init_opentelemetry,
    shutdown_opentelemetry,
)
from app.observability.tracing import (
    get_current_trace_id,
    trace_async_span,
)
from app.orchestration.orchestrator import Orchestrator
from app.orchestration.task_manager import TaskManager
from app.orchestration.workflow import WorkflowDeps
from app.rule_governance.service import RuleGovernanceService
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService
from app.services.document_processor import DocumentProcessor
from app.services.document_service import DocumentService

setup_logging()

settings = get_settings()
logger = logging.getLogger(__name__)


async def validate_user_roles() -> None:
    """Reject unsupported persisted application roles."""

    collection = get_database()[
        settings.users_collection
    ]

    invalid_count = await collection.count_documents(
        {
            "role": {
                "$nin": [USER, ADMIN],
            },
        }
    )

    if invalid_count:
        raise RuntimeError(
            f"{invalid_count} account(s) contain unsupported roles. "
            "Run app.database.migrate_user_roles before startup."
        )

    active_admins = await collection.count_documents(
        {
            "role": ADMIN,
            "is_active": True,
        }
    )

    if active_admins == 0:
        logger.warning(
            "No active database administrator exists. "
            "Administrative account provisioning is required."
        )

    logger.info(
        "User role validation completed; active admins=%d",
        active_admins,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    processor = None
    orchestrator = None

    try:
        if settings.otel_enabled:
            init_opentelemetry(
                service_name=settings.app_name,
                environment=settings.app_env,
                otlp_endpoint=settings.otel_otlp_endpoint,
                enable_prometheus=(
                    settings.otel_prometheus_enabled
                ),
            )

        await connect_to_mongo()

        # Validate roles before recovering background jobs.
        await validate_user_roles()

        await ensure_indexes()

        user_store = MongoUserStore()

        await user_store.ensure_indexes()

        app.state.auth = AuthService(
            user_store
        )

        knowledge_backend = MongoKnowledgeBackend()

        await knowledge_backend.ensure_index()

        if settings.app_env == "development":
            if not configured_keys():
                logger.info(
                    "Development API keys are unavailable. "
                    "JWT authentication remains supported."
                )

            if settings.enable_dev_endpoints:
                logger.warning(
                    "Development endpoints are enabled "
                    "(synthetic data only)"
                )

        elif settings.enable_dev_endpoints:
            logger.warning(
                "Development endpoints remain disabled "
                "outside development"
            )

        document_store = MongoDocumentStore()

        processor = DocumentProcessor(
            document_store
        )

        app.state.documents = DocumentService(
            document_store,
            processor,
        )

        await processor.recover_orphans()

        job_store = MongoJobStore()
        review_store = MongoReviewStore()

        reviews = ReviewService(
            review_store
        )

        rule_governance = RuleGovernanceService(
            auth_service=app.state.auth,
        )

        workflow_deps = WorkflowDeps(
            rule_governance=rule_governance,
        )

        orchestrator = Orchestrator(
            TaskManager(
                job_store,
                on_finished=reviews.on_job_finished,
            ),
            reviews=reviews,
            workflow_deps=workflow_deps,
        )

        app.state.job_store = job_store
        app.state.reviews = reviews

        app.state.approvals = ApprovalService(
            review_store
        )

        app.state.escalations = EscalationService(
            review_store
        )

        app.state.orchestrator = orchestrator

        app.state.audit = AuditService(
            MongoAuditStore()
        )

        await orchestrator.startup()

        logger.info(
            "LegalMind application startup completed"
        )

        yield

    finally:
        try:
            if processor is not None:
                await processor.shutdown()

        finally:
            try:
                if orchestrator is not None:
                    await orchestrator.shutdown()

            finally:
                try:
                    await close_mongo_connection()

                finally:
                    shutdown_opentelemetry()


app = FastAPI(
    title=settings.app_name,
    description=(
        "Multi-Agent Contract Intelligence "
        "& Compliance System"
    ),
    version="0.1.0",
    lifespan=lifespan,
)

register_exception_handlers(app)
register_security_middleware(app)

app.add_middleware(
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
        "Content-Disposition",
    ],
)


@app.middleware("http")
async def observability_middleware(
    request: Request,
    call_next,
):
    if request.url.path.startswith("/metrics"):
        return await call_next(request)

    start = time.perf_counter()
    status_code = 500

    async with trace_async_span(
        f"HTTP {request.method} {request.url.path}",
        attributes={
            "http.method": request.method,
            "http.route": request.url.path,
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
                response.headers[
                    "X-Trace-Id"
                ] = trace_id

            return response

        finally:
            latency_ms = (
                time.perf_counter() - start
            ) * 1000

            record_request(
                endpoint=request.url.path,
                method=request.method,
                status_code=status_code,
                latency_ms=latency_ms,
            )


if settings.otel_prometheus_enabled:

    @app.get(
        "/metrics",
        include_in_schema=False,
    )
    async def prometheus_metrics():
        return Response(
            content=generate_latest(),
            media_type=CONTENT_TYPE_LATEST,
        )


app.include_router(health.router)
app.include_router(api_router)
