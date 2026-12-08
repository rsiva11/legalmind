from fastapi import APIRouter, Depends

from app.api.v1 import analysis, dev, documents, observability, review
from app.config import get_settings
from app.core.security import require_role

from app.api.v1 import analysis, auth, dev, documents, observability, review

from app.api.v1 import analysis, auth, dev, documents, observability, review, users

from app.api.v1 import analysis, auth, chat, dev, documents, observability, review, users

from app.api.v1 import analysis, auth, chat, compliance, dev, documents, observability, review, risks, users

from app.api.v1 import analysis, auth, chat, compliance, dev, documents, observability, reports, review, risks, users

from app.api.v1 import analysis, audit, auth, chat, compliance, dev, documents, observability, reports, review, risks, users


def build_api_router(*, dev_endpoints: bool = False) -> APIRouter:
    router = APIRouter(prefix="/api/v1")
    router.include_router(
        documents.router, prefix="/documents", tags=["documents"],
        dependencies=[Depends(require_role("user", "reviewer"))],  # uploads used to be open to anyone
    )
    router.include_router(analysis.router, prefix="/analysis", tags=["analysis"])
    router.include_router(review.router, prefix="/review", tags=["review"])
    router.include_router(observability.router, prefix="/observability", tags=["observability"])

    router.include_router(users.router, prefix="/users", tags=["users"])

    router.include_router(chat.router, prefix="/chat", tags=["chat"])

    router.include_router(auth.router, prefix="/auth", tags=["auth"])

    router.include_router(compliance.router, prefix="/compliance", tags=["compliance"])
    router.include_router(risks.router, prefix="/risks", tags=["risks"])

    router.include_router(reports.router, prefix="/reports", tags=["reports"])

    router.include_router(audit.router, prefix="/audit", tags=["audit"])

    if dev_endpoints:
        router.include_router(dev.router, prefix="/dev", tags=["dev: synthetic data, development only"])
    return router


def _dev_enabled() -> bool:
    s = get_settings()
    return s.enable_dev_endpoints and s.app_env == "development"


api_router = build_api_router(dev_endpoints=_dev_enabled())