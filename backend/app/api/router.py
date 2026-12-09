
"""Central API router and endpoint registration."""

from fastapi import APIRouter, Depends

from app.api.v1 import (
    analysis,
    audit,
    auth,
    chat,
    compliance,
    dev,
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
    router = APIRouter(prefix="/api/v1")

    router.include_router(
        documents.router,
        prefix="/documents",
        tags=["documents"],
        dependencies=[
            Depends(require_role(USER, ADMIN)),
        ],
    )

    router.include_router(
        analysis.router,
        prefix="/analysis",
        tags=["analysis"],
    )

    router.include_router(
        review.router,
        prefix="/review",
        tags=["review"],
    )

    router.include_router(
        observability.router,
        prefix="/observability",
        tags=["observability"],
    )

    router.include_router(
        users.router,
        prefix="/users",
        tags=["users"],
    )

    router.include_router(
        chat.router,
        prefix="/chat",
        tags=["chat"],
    )

    router.include_router(
        auth.router,
        prefix="/auth",
        tags=["auth"],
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

    router.include_router(
        reports.router,
        prefix="/reports",
        tags=["reports"],
    )

    router.include_router(
        audit.router,
        prefix="/audit",
        tags=["audit"],
    )

    if dev_endpoints:
        router.include_router(
            dev.router,
            prefix="/dev",
            tags=["dev: synthetic data, development only"],
        )

    return router


def _dev_enabled() -> bool:
    settings = get_settings()

    return (
        settings.enable_dev_endpoints
        and settings.app_env == "development"
    )


api_router = build_api_router(
    dev_endpoints=_dev_enabled(),
)
