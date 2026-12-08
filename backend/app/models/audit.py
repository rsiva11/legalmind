from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

AuditStatus = Literal["ok", "denied", "failed"]


class AuditEvent(BaseModel):
    audit_id: str
    action: str = Field(max_length=80)
    actor_id: str = Field(max_length=100)
    actor_role: str = Field(max_length=30)
    resource_type: str = Field(max_length=40)
    resource_id: str = Field(max_length=100)
    status: AuditStatus = "ok"
    trace_id: str | None = None
    metadata: dict[str, Any] = {}  # strictly non-sensitive counts/codes only
    created_at: datetime