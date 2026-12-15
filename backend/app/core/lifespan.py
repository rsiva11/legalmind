
"""LegalMind application startup and shutdown lifecycle."""

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI

from app.agents.verification.optimized_agent import (
    OptimizedVerificationAgent,
)
from app.config import get_settings
from app.core.roles import ADMIN, USER
from app.core.security import configured_keys
from app.database.indexes import ensure_indexes
from app.database.mongodb import (
    close_mongo_connection,
    connect_to_mongo,
    get_database,
)
from app.database.repositories.audit_repository import (
    MongoAuditStore,
)
from app.database.repositories.contract_repository import (
    MongoDocumentStore,
)
from app.database.repositories.job_repository import (
    MongoJobStore,
)
from app.database.repositories.review_repository import (
    MongoReviewStore,
)
from app.database.repositories.user_repository import (
    MongoUserStore,
)
from app.human_review.approval_service import (
    ApprovalService,
)
from app.human_review.escalation import (
    EscalationService,
)
from app.human_review.review_service import (
    ReviewService,
)
from app.knowledge.knowledge_store import (
    MongoKnowledgeBackend,
)
from app.observability.opentelemetry import (
    init_opentelemetry,
    shutdown_opentelemetry,
)
from app.orchestration.orchestrator import Orchestrator
from app.orchestration.task_manager import TaskManager
from app.orchestration.workflow import WorkflowDeps
from app.rule_governance.service import (
    RuleGovernanceService,
)
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService
from app.services.document_processor import (
    DocumentProcessor,
)
from app.services.document_service import DocumentService


logger = logging.getLogger(__name__)


async def validate_user_roles() -> None:
    """Validate persisted application account roles."""

    settings = get_settings()

    collection = get_database()[
        settings.users_collection
    ]

    invalid_count = await collection.count_documents(
        {
            "role": {
                "$nin": [USER, ADMIN],
            },
        },
    )

    if invalid_count:
        raise RuntimeError(
            f"{invalid_count} account(s) contain "
            "unsupported roles. Run "
            "app.database.migrate_user_roles "
            "before startup."
        )

    active_admins = await collection.count_documents(
        {
            "role": ADMIN,
            "is_active": True,
        },
    )

    if active_admins == 0:
        logger.warning(
            "No active database administrator exists. "
            "Administrative account provisioning "
            "is required.",
        )

    logger.info(
        "User role validation completed; "
        "active admins=%d",
        active_admins,
    )


def _log_environment_configuration() -> None:
    """Report configuration without exposing secrets."""

    settings = get_settings()

    if settings.app_env == "development":
        if not configured_keys():
            logger.info(
                "Development API keys are unavailable. "
                "JWT authentication remains supported.",
            )

        if settings.enable_dev_endpoints:
            logger.warning(
                "Development endpoints are enabled "
                "(synthetic data only)",
            )

    elif settings.enable_dev_endpoints:
        logger.warning(
            "Development endpoints remain disabled "
            "outside development",
        )

    logger.info(
        "Analysis performance configuration: "
        "verification_parallel_batches=%d "
        "groq_tpm_limit=%d "
        "groq_tpm_safety=%.2f "
        "analysis_token_budget=%d "
        "workflow_timeout_seconds=%.1f",
        settings.verification_max_parallel_batches,
        settings.groq_tpm_limit,
        settings.groq_tpm_safety,
        settings.analysis_token_budget,
        settings.workflow_timeout_seconds,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize application services and release resources."""

    settings = get_settings()

    processor: DocumentProcessor | None = None
    orchestrator: Orchestrator | None = None

    app.state.ready = False

    # Validate before opening network connections or starting services.
    settings.validate_runtime_credentials()

    try:
        # 1. Initialize observability.

        if settings.otel_enabled:
            init_opentelemetry(
                service_name=settings.app_name,
                environment=settings.app_env,
                otlp_endpoint=settings.otel_otlp_endpoint,
                enable_prometheus=(
                    settings.otel_prometheus_enabled
                ),
            )

        # 2. Initialize database.

        await connect_to_mongo()

        await validate_user_roles()

        await ensure_indexes()

        # 3. Initialize authentication and knowledge.

        user_store = MongoUserStore()

        await user_store.ensure_indexes()

        auth_service = AuthService(
            user_store,
        )

        app.state.auth = auth_service

        knowledge_backend = MongoKnowledgeBackend()

        await knowledge_backend.ensure_index()

        _log_environment_configuration()

        # 4. Initialize document processing.

        document_store = MongoDocumentStore()

        processor = DocumentProcessor(
            document_store,
        )

        document_service = DocumentService(
            document_store,
            processor,
        )

        app.state.documents = document_service

        await processor.recover_orphans()

        # 5. Initialize jobs and human review.

        job_store = MongoJobStore()

        review_store = MongoReviewStore()

        review_service = ReviewService(
            review_store,
        )

        approval_service = ApprovalService(
            review_store,
        )

        escalation_service = EscalationService(
            review_store,
        )

        audit_service = AuditService(
            MongoAuditStore(),
        )

        # 6. Initialize legal intelligence orchestration.

        rule_governance = RuleGovernanceService(
            auth_service=auth_service,
        )

        # Optimized semantic verification is injected here.
        # All other workflow dependencies remain unchanged.
        workflow_deps = WorkflowDeps(
            rule_governance=rule_governance,
            verification=OptimizedVerificationAgent(),
        )

        task_manager = TaskManager(
            job_store,
            on_finished=review_service.on_job_finished,
        )

        orchestrator = Orchestrator(
            task_manager,
            reviews=review_service,
            workflow_deps=workflow_deps,
            document_store=document_store,
        )

        # 7. Register application services.

        app.state.job_store = job_store

        app.state.reviews = review_service

        app.state.approvals = approval_service

        app.state.escalations = escalation_service

        app.state.audit = audit_service

        app.state.orchestrator = orchestrator

        # 8. Recover jobs and enable readiness.

        await orchestrator.startup()

        app.state.ready = True

        logger.info(
            "LegalMind application startup completed: "
            "optimized_verification_enabled=true "
            "parallel_batches=%d",
            settings.verification_max_parallel_batches,
        )

        yield

    finally:
        app.state.ready = False

        logger.info(
            "LegalMind application shutdown started",
        )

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

        logger.info(
            "LegalMind application shutdown completed",
        )
