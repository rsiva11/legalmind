import logging
from collections.abc import Callable
from datetime import datetime
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from app.human_review.review_rules import allowed_decisions
from app.schemas.review import Review, ReviewEvent
from app.utils.time_utils import utc_now

logger = logging.getLogger(__name__)

MIN_REJECT_NOTE = 10
MIN_REPLACEMENT = 20
_STATUS = {"approve": "approved", "reject": "rejected", "modify": "modified"}
_MESSAGES = {
    "not_found": "Review not found",
    "already_decided": "This review has already been decided",
    "not_allowed": "That decision is not allowed for this kind of result",
    "note_required": f"A note of at least {MIN_REJECT_NOTE} characters is required to reject a result",
    "replacement_required": f"Replacement text of at least {MIN_REPLACEMENT} characters is required to modify a result",
    "unexpected_replacement": "Replacement text can only be sent with a modify decision",
}


class Decision(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"decision": "approve", "note": "Checked against the contract."}]}
    )
    decision: Literal["approve", "reject", "modify"]
    note: str | None = Field(None, max_length=2000)
    replacement_text: str | None = Field(None, max_length=3000)


class DecisionError(Exception):
    """A decision was refused. The message is fixed text, safe to show."""

    def __init__(self, code: str) -> None:
        super().__init__(_MESSAGES[code])
        self.code = code
        self.message = _MESSAGES[code]


class DecisionStore(Protocol):
    async def get(self, review_id: str) -> dict | None: ...
    async def decide_if_pending(self, review_id: str, fields: dict, event: dict) -> bool: ...


class ApprovalService:
    def __init__(self, store: DecisionStore, *, now: Callable[[], datetime] = utc_now) -> None:
        self._store = store
        self._now = now

    async def decide(self, review_id: str, reviewer_id: str, decision: Decision) -> Review:
        doc = await self._store.get(review_id)
        if doc is None:
            raise DecisionError("not_found")
        review = Review.model_validate(doc)
        if review.status != "pending":
            raise DecisionError("already_decided")
        if decision.decision not in allowed_decisions(review.workflow):
            raise DecisionError("not_allowed")

        note = (decision.note or "").strip() or None
        replacement = (decision.replacement_text or "").strip() or None
        if decision.decision == "reject" and (note is None or len(note) < MIN_REJECT_NOTE):
            raise DecisionError("note_required")
        if decision.decision == "modify" and (replacement is None or len(replacement) < MIN_REPLACEMENT):
            raise DecisionError("replacement_required")
        if decision.decision != "modify" and replacement is not None:
            raise DecisionError("unexpected_replacement")

        at = self._now()
        fields = {
            "status": _STATUS[decision.decision],
            "decided_at": at.isoformat(),
            "reviewer_id": reviewer_id,
            "note": note,
            "replacement_text": replacement,
        }
        event = ReviewEvent(at=at, actor=reviewer_id, action=_STATUS[decision.decision]).model_dump(mode="json")
        # The update only applies while the review is still pending, so two reviewers can never both win
        if not await self._store.decide_if_pending(review_id, fields, event):
            raise DecisionError("already_decided")
        logger.info("Review decided id=%s decision=%s", review_id, decision.decision)  # no free text in logs
        updated = await self._store.get(review_id)
        return Review.model_validate(updated)