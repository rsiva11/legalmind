import logging
import time
from contextlib import asynccontextmanager

from app.human_review.escalation import EscalationService

from fastapi import FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.api.router import api_router
from app.api.v1 import health
from app.config import get_settings
from app.core.logging import setup_logging
from app.core.security import configured_keys
from app.database.mongodb import close_mongo_connection, connect_to_mongo
from app.database.repositories.contract_repository import MongoDocumentStore
from app.database.repositories.job_repository import MongoJobStore
from app.database.repositories.review_repository import MongoReviewStore
from app.database.repositories.user_repository import MongoUserStore
from app.human_review.approval_service import ApprovalService
from app.human_review.review_service import ReviewService
from app.observability.metrics import record_request
from app.observability.opentelemetry import init_opentelemetry, shutdown_opentelemetry
from app.observability.tracing import get_current_trace_id, trace_async_span
from app.orchestration.orchestrator import Orchestrator
from app.orchestration.task_manager import TaskManager
from app.services.auth_service import AuthService
from app.services.document_processor import DocumentProcessor
from app.services.document_service import DocumentService

from fastapi.middleware.cors import CORSMiddleware
from app.database.repositories.audit_repository import MongoAuditStore
from app.services.audit_service import AuditService

from app.core.exceptions import register_exception_handlers
from app.core.middleware import register_security_middleware
from app.database.indexes import ensure_indexes

from app.orchestration.workflow import WorkflowDeps
from app.rule_governance.service import RuleGovernanceService
from app.knowledge.knowledge_store import MongoKnowledgeBackend


setup_logging()
settings = get_settings()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.otel_enabled:
        init_opentelemetry(
            service_name=settings.app_name,
            environment=settings.app_env,
            otlp_endpoint=settings.otel_otlp_endpoint,
            enable_prometheus=settings.otel_prometheus_enabled,
        )
    await connect_to_mongo()
    await ensure_indexes()
    # Ensure the dedicated legal knowledge vector index exists.
    knowledge_backend = MongoKnowledgeBackend()
    await knowledge_backend.ensure_index()
    if not configured_keys():
        logger.warning("No valid API keys are configured: every protected endpoint will answer 401")
    if settings.enable_dev_endpoints:
        if settings.app_env == "development":
            logger.warning("Development endpoints are ENABLED (synthetic data only)")
        else:
            logger.error("ENABLE_DEV_ENDPOINTS is set but APP_ENV is not 'development': they stay off")

    document_store = MongoDocumentStore()
    processor = DocumentProcessor(document_store)
    app.state.documents = DocumentService(document_store, processor)
    await processor.recover_orphans()

    user_store = MongoUserStore()
    await user_store.ensure_indexes()
    app.state.auth = AuthService(user_store)

    job_store, review_store = MongoJobStore(), MongoReviewStore()
    reviews = ReviewService(review_store)
    rule_governance = RuleGovernanceService(
        auth_service=app.state.auth,
    )

    workflow_deps = WorkflowDeps(
        rule_governance=rule_governance,
    )

    orchestrator = Orchestrator(
        TaskManager(job_store, on_finished=reviews.on_job_finished),
        reviews=reviews,
        workflow_deps=workflow_deps,
    )
    app.state.job_store = job_store
    app.state.reviews = reviews
    app.state.approvals = ApprovalService(review_store)
    app.state.escalations = EscalationService(review_store)
    app.state.orchestrator = orchestrator

    app.state.audit = AuditService(MongoAuditStore())

    await orchestrator.startup()  # marks jobs left running by a previous process as failed
    try:
        yield
    finally:
        await processor.shutdown()
        await orchestrator.shutdown()
        await close_mongo_connection()
        shutdown_opentelemetry()


app = FastAPI(
    title=settings.app_name,
    description="Multi-Agent Contract Intelligence & Compliance System",
    version="0.1.0",
    lifespan=lifespan,
)
register_exception_handlers(app)
register_security_middleware(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Trace-Id", "Content-Disposition"],
)

@app.middleware("http")
async def observability_middleware(request: Request, call_next):
    if request.url.path.startswith("/metrics"):
        return await call_next(request)

    start = time.perf_counter()
    status_code = 500
    async with trace_async_span(
        f"HTTP {request.method} {request.url.path}",
        attributes={"http.method": request.method, "http.route": request.url.path},
    ) as span:
        trace_id = get_current_trace_id()
        try:
            response = await call_next(request)
            status_code = response.status_code
            span.set_attribute("http.status_code", status_code)
            if trace_id:
                response.headers["X-Trace-Id"] = trace_id
            return response
        finally:
            latency_ms = (time.perf_counter() - start) * 1000
            record_request(
                endpoint=request.url.path,
                method=request.method,
                status_code=status_code,
                latency_ms=latency_ms,
            )

if settings.otel_prometheus_enabled:
    @app.get("/metrics", include_in_schema=False)
    async def prometheus_metrics():
        return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

app.include_router(health.router)  # /health (unversioned, for infrastructure)
app.include_router(api_router)  # /api/v1/... (needs an API key)