"""Audit event retrieval controller."""

from datetime import datetime

from fastapi import HTTPException, status

from app.models.audit import AuditEvent
from app.services.audit_service import AuditService


class AuditController:
    """Coordinate audit event retrieval."""

    def __init__(
        self,
        service: AuditService | None,
    ) -> None:
        self._service = service

    async def list_events(
        self,
        *,
        action: str | None = None,
        resource_id: str | None = None,
        limit: int = 50,
        window: tuple[datetime, datetime] | None = None,
    ) -> list[AuditEvent]:
        """Retrieve audit events using validated filters."""

        if self._service is None:
            raise HTTPException(
                status_code=(
                    status.HTTP_503_SERVICE_UNAVAILABLE
                ),
                detail="Audit service is not initialized",
            )

        return await self._service.list_events(
            action=action,
            resource_id=resource_id,
            limit=limit,
            **({"window": window} if window is not None else {}),
        )