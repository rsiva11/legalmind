"""Centralized LegalMind API registration."""

from fastapi import APIRouter, Depends

from app.api.v1 import (
    analysis,
    audit,
    auth,
    chat,
    compliance,
    documents,
    observability,
    reports,
    review,
    risks,
    users,
)
from app.config import get_settings
from app.core.roles import ADMIN, USER
from app.core.security import require_role


def build_api_router(
    *,
    dev_endpoints: bool = False,
) -> APIRouter:
    """Construct the versioned application API router."""

    router = APIRouter(
        prefix="/api/v1",
    )

    # ---------------------------------------------------------
    # Identity and access management.
    # ---------------------------------------------------------

    router.include_router(
        auth.router,
        prefix="/auth",
        tags=["auth"],
    )

    router.include_router(
        users.router,
        prefix="/users",
        tags=["users"],
    )

    # ---------------------------------------------------------
    # Document management (canonical contract resource lifecycle).
    # Analysis jobs, assessments and reports have their own routers below.
    # No separate /contracts alias: preserve one authorization path.
    # ---------------------------------------------------------

    router.include_router(
        documents.router,
        prefix="/documents",
        tags=["documents"],
        dependencies=[
            Depends(require_role(USER, ADMIN)),
        ],
    )

    # ---------------------------------------------------------
    # Legal intelligence operations.
    # ---------------------------------------------------------

    router.include_router(
        analysis.router,
        prefix="/analysis",
        tags=["analysis"],
    )

    router.include_router(
        chat.router,
        prefix="/chat",
        tags=["chat"],
    )

    router.include_router(
        compliance.router,
        prefix="/compliance",
        tags=["compliance"],
    )

    router.include_router(
        risks.router,
        prefix="/risks",
        tags=["risks"],
    )

    # ---------------------------------------------------------
    # Human review and legal report generation.
    # ---------------------------------------------------------

    router.include_router(
        review.router,
        prefix="/review",
        tags=["review"],
    )

    router.include_router(
        reports.router,
        prefix="/reports",
        tags=["reports"],
    )

    # ---------------------------------------------------------
    # Audit and operational observability.
    # ---------------------------------------------------------

    router.include_router(
        audit.router,
        prefix="/audit",
        tags=["audit"],
    )

    router.include_router(
        observability.router,
        prefix="/observability",
        tags=["observability"],
    )

    # ---------------------------------------------------------
    # Development-only diagnostic operations.
    # ---------------------------------------------------------

    settings = get_settings()

    if (
        dev_endpoints
        and settings.development_access_enabled
    ):
        from app.api.v1 import dev

        router.include_router(
            dev.router,
            prefix="/dev",
            tags=[
                "dev: synthetic data, development only",
            ],
        )

    return router


def _dev_enabled() -> bool:
    """Determine whether development APIs are permitted."""

    settings = get_settings()

    return settings.development_access_enabled


# Preserve compatibility with existing application imports.

api_router = build_api_router(
    dev_endpoints=_dev_enabled(),
)