"""Centralized LegalMind application dependency injection."""

from typing import TypeVar, cast

from fastapi import HTTPException, Request, status

from app.database.repositories.job_repository import MongoJobStore
from app.human_review.approval_service import ApprovalService
from app.human_review.escalation import EscalationService
from app.human_review.review_service import ReviewService
from app.orchestration.orchestrator import Orchestrator
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService
from app.services.document_service import DocumentService


T = TypeVar("T")


def _require_service(
    request: Request,
    name: str,
    service_type: type[T],
) -> T:
    """Resolve a required application service."""

    service = getattr(
        request.app.state,
        name,
        None,
    )

    if service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Application service is unavailable",
            headers={
                "Cache-Control": "no-store",
            },
        )

    return cast(T, service)


def get_orchestrator(
    request: Request,
) -> Orchestrator:
    """Resolve the workflow orchestrator."""

    return _require_service(
        request,
        "orchestrator",
        Orchestrator,
    )


def get_review_service(
    request: Request,
) -> ReviewService:
    """Resolve the human review service."""

    return _require_service(
        request,
        "reviews",
        ReviewService,
    )


def get_approval_service(
    request: Request,
) -> ApprovalService:
    """Resolve the review approval service."""

    return _require_service(
        request,
        "approvals",
        ApprovalService,
    )


def get_job_store(
    request: Request,
) -> MongoJobStore:
    """Resolve the background job repository."""

    return _require_service(
        request,
        "job_store",
        MongoJobStore,
    )


def get_document_service(
    request: Request,
) -> DocumentService:
    """Resolve the document lifecycle service."""

    return _require_service(
        request,
        "documents",
        DocumentService,
    )


def get_auth_service(
    request: Request,
) -> AuthService:
    """Resolve the authentication service."""

    return _require_service(
        request,
        "auth",
        AuthService,
    )


def get_escalation_service(
    request: Request,
) -> EscalationService:
    """Resolve the human review escalation service."""

    return _require_service(
        request,
        "escalations",
        EscalationService,
    )


def get_audit_service(
    request: Request,
) -> AuditService | None:
    """Resolve the optional audit service."""

    return getattr(
        request.app.state,
        "audit",
        None,
    )