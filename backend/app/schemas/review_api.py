"""Public API schemas for restricted human review operations."""

from pydantic import BaseModel, Field

from app.orchestration.task_manager import Job
from app.schemas.review import Review


class ReviewBrief(BaseModel):
    """Concise information supporting human review decisions."""

    document_name: str | None = None

    overview: str | None = None

    key_facts: list[str] = Field(
        default_factory=list,
    )

    risk_level: str | None = None

    risk_points: int | None = None

    compliance_counts: dict[str, int] = Field(
        default_factory=dict,
    )

    withheld_items: list[str] = Field(
        default_factory=list,
    )

    model_answer: str | None = None


class ReviewDetail(BaseModel):
    """Restricted analysis and review information."""

    review: Review

    brief: ReviewBrief

    job: Job | None = None

    allowed_decisions: list[str]


class EscalateRequest(BaseModel):
    """Request to escalate an existing review."""

    code: str = Field(
        default="manual_escalation",
        max_length=60,
    )