"""Administrator-only audit event routes."""

from fastapi import (
    APIRouter,
    Depends,
    Query,
)

from datetime import datetime

from app.utils.date_window import get_date_window
from app.controllers.audit_controller import AuditController
from app.core.roles import ADMIN
from app.core.security import Actor, require_role
from app.dependencies import get_audit_service
from app.models.audit import AuditEvent
from app.services.audit_service import AuditService

router = APIRouter()


@router.get(
    "",
    response_model=list[AuditEvent],
)
async def list_audit_events(
    action: str | None = Query(
        None,
        max_length=80,
        description="Filter by audit action",
    ),
    resource_id: str | None = Query(
        None,
        max_length=100,
        description="Filter by resource ID",
    ),
    limit: int = Query(
        50,
        ge=1,
        le=200,
    ),
    window: tuple[datetime, datetime] | None = Depends(get_date_window),
    actor: Actor = Depends(require_role(ADMIN)),
    audit: AuditService | None = Depends(
        get_audit_service,
    ),
) -> list[AuditEvent]:
    """Return recent authorized audit events."""

    return await AuditController(audit).list_events(
        action=action,
        resource_id=resource_id,
        limit=limit,
        window=window,
    )