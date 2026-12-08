from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.security import Actor, require_role
from app.dependencies import get_audit_service
from app.models.audit import AuditEvent
from app.services.audit_service import AuditService

router = APIRouter()


@router.get("", response_model=list[AuditEvent])
async def list_audit_events(
    action: str | None = Query(None, max_length=80, description="Filter by action (e.g. review_decided, document_uploaded)"),
    resource_id: str | None = Query(None, max_length=100, description="Filter by document_id, job_id, review_id, or user_id"),
    limit: int = Query(50, ge=1, le=200),
    actor: Actor = Depends(require_role("reviewer", "senior")),
    audit: AuditService | None = Depends(get_audit_service),
):
    """Return recent audit events with OTel trace_id (reviewer/senior only)."""
    if audit is None:
        raise HTTPException(status_code=503, detail="Audit service is not initialized")
    return await audit.list_events(action=action, resource_id=resource_id, limit=limit)