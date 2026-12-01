"""Senior-reviewer escalation and overdue SLA handling for Human Review."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Protocol

from app.observability.metrics import record_human_review
from app.schemas.review import Review, ReviewEvent
from app.utils.time_utils import utc_now

logger = logging.getLogger(__name__)

QUEUE_PAGE = 200
DEFAULT_SLA_HOURS = {"high": 4, "normal": 24}

ALLOWED_ESCALATION_CODES = frozenset(
    {
        "manual_escalation",
        "sla_overdue",
        "complex_legal_issue",
        "high_risk_override",
        "policy_conflict",
    }
)

_MESSAGES = {
    "not_found": "Review not found",
    "already_decided": "This review has already been decided",
    "already_senior": "This review is already escalated to a senior reviewer",
    "invalid_code": "Invalid escalation reason code",
}


class EscalationError(Exception):
    """An escalation was refused. The message is fixed text, safe to show."""

    def __init__(self, code: str) -> None:
        super().__init__(_MESSAGES[code])
        self.code = code
        self.message = _MESSAGES[code]


class EscalationStore(Protocol):
    async def get(self, review_id: str) -> dict | None: ...
    async def list_pending(self, limit: int) -> list[dict]: ...
    async def escalate_if_pending(self, review_id: str, fields: dict, event: dict) -> bool: ...


def sla_deadline(review: Review, *, sla_hours: dict[str, int] | None = None) -> datetime:
    """Return the UTC deadline after which a pending review is overdue."""
    hours_map = sla_hours or DEFAULT_SLA_HOURS
    hours = hours_map.get(review.priority, 24)
    return review.created_at + timedelta(hours=hours)


def is_overdue(
    review: Review,
    *,
    now: datetime | None = None,
    sla_hours: dict[str, int] | None = None,
) -> bool:
    """Deterministic check: True only if pending and past its SLA deadline."""
    if review.status != "pending":
        return False
    current = now or utc_now()
    return current >= sla_deadline(review, sla_hours=sla_hours)


class EscalationService:
    def __init__(
        self,
        store: EscalationStore,
        *,
        now: Callable[[], datetime] = utc_now,
        sla_hours: dict[str, int] | None = None,
    ) -> None:
        self._store = store
        self._now = now
        self._sla_hours = sla_hours or DEFAULT_SLA_HOURS

    async def escalate(
        self,
        review_id: str,
        actor_id: str,
        *,
        code: str = "manual_escalation",
    ) -> Review:
        """Promote a pending reviewer-level review to senior level."""
        if code not in ALLOWED_ESCALATION_CODES:
            raise EscalationError("invalid_code")

        doc = await self._store.get(review_id)
        if doc is None:
            raise EscalationError("not_found")
        review = Review.model_validate(doc)
        if review.status != "pending":
            raise EscalationError("already_decided")
        if review.level == "senior":
            raise EscalationError("already_senior")

        at = self._now()
        fields = {"level": "senior", "priority": "high"}
        event = ReviewEvent(
            at=at,
            actor=actor_id,
            action="escalated",
            code=code,
        ).model_dump(mode="json")

        if not await self._store.escalate_if_pending(review_id, fields, event):
            # Re-check to give an accurate reason if a race occurred
            latest = await self._store.get(review_id)
            if latest and Review.model_validate(latest).level == "senior":
                raise EscalationError("already_senior")
            raise EscalationError("already_decided")

        record_human_review(decision="escalated_senior", risk_level=review.priority)
        logger.info("Review escalated id=%s level=senior code=%s", review_id, code)
        updated = await self._store.get(review_id)
        return Review.model_validate(updated)

    async def list_overdue(self, limit: int = 50) -> list[Review]:
        """Return pending reviews past their SLA deadline, oldest first."""
        current = self._now()
        pending = [Review.model_validate(d) for d in await self._store.list_pending(QUEUE_PAGE)]
        overdue = [r for r in pending if is_overdue(r, now=current, sla_hours=self._sla_hours)]
        overdue.sort(key=lambda r: (r.priority != "high", r.created_at))
        return overdue[:limit]

    async def escalate_overdue(self, actor_id: str = "system") -> list[Review]:
        """Escalate all overdue reviewer-level reviews to senior level."""
        current = self._now()
        pending = [Review.model_validate(d) for d in await self._store.list_pending(QUEUE_PAGE)]
        escalated: list[Review] = []
        for review in pending:
            if review.level != "reviewer":
                continue
            if not is_overdue(review, now=current, sla_hours=self._sla_hours):
                continue
            try:
                updated = await self.escalate(review.review_id, actor_id, code="sla_overdue")
                escalated.append(updated)
            except EscalationError:
                continue  # already decided or escalated concurrently
        return escalated