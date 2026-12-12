"""Audit logging service. Records non-sensitive metadata and active OTel trace_id."""

from __future__ import annotations

from datetime import datetime
import logging
import uuid
from typing import Any, Protocol

from app.core.security import Actor
from app.models.audit import AuditEvent, AuditStatus
from app.observability.tracing import get_current_trace_id
from app.utils.time_utils import utc_now

logger = logging.getLogger(__name__)


class AuditStore(Protocol):
    async def create(self, doc: dict) -> None: ...
    async def list_events(
        self, *, action: str | None = None, resource_id: str | None = None, limit: int = 50,
        window: tuple[datetime, datetime] | None = None
    ) -> list[dict]: ...


class AuditService:
    def __init__(self, store: AuditStore) -> None:
        self._store = store

    async def log_event(
        self,
        *,
        actor: Actor,
        action: str,
        resource_type: str,
        resource_id: str,
        status: AuditStatus = "ok",
        metadata: dict[str, Any] | None = None,
    ) -> AuditEvent | None:
        event = AuditEvent(
            audit_id=uuid.uuid4().hex,
            action=action,
            actor_id=actor.actor_id,
            actor_role=actor.role,
            resource_type=resource_type,
            resource_id=resource_id,
            status=status,
            trace_id=get_current_trace_id(),
            metadata=metadata or {},
            created_at=utc_now(),
        )
        try:
            await self._store.create(event.model_dump(mode="json"))
            return event
        except Exception as exc:
            logger.error("Failed to write audit event action=%s: %s", action, type(exc).__name__)
            return None

    async def list_events(
        self,
        *,
        action: str | None = None,
        resource_id: str | None = None,
        limit: int = 50,
        window: tuple[datetime, datetime] | None = None,
    ) -> list[AuditEvent]:
        docs = await self._store.list_events(action=action, resource_id=resource_id, limit=limit, **({"window": window} if window is not None else {}))
        return [AuditEvent.model_validate(d) for d in docs]