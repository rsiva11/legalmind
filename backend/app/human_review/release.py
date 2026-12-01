from typing import Literal

from pydantic import BaseModel

from app.agents.document_qa.schemas import DocumentAnswer
from app.agents.legal_assistant.schemas import LegalAnswer
from app.agents.summary.agent import render_markdown
from app.agents.summary.schemas import SummaryReport
from app.business_logic.recommendation_engine import Recommendation
from app.config import get_settings
from app.orchestration.task_manager import Job
from app.schemas.review import Review

NOTICES = {
    "running": "Your request is still being processed.",
    "failed": "The request could not be completed.",
    "pending_review": "This result is waiting for human review before it can be shown.",
    "rejected": "A reviewer did not approve this result, so it cannot be shown.",
    "flagged": "This result was flagged for review and has not been reviewed yet.",
}


class ReleasedResult(BaseModel):
    """The only shape the API may return to a user. Internal fields never appear here."""

    job_id: str
    workflow: str
    status: Literal["running", "failed", "pending_review", "rejected", "released"]
    notice: str | None = None
    reviewed: bool = False
    reviewer_note: str | None = None
    legal_answer: LegalAnswer | None = None
    document_answer: DocumentAnswer | None = None
    summary: SummaryReport | None = None
    recommendations: list[Recommendation] = []
    warnings: list[str] = []


def _public(answer):
    """rejected_reason is for reviewers and logs, not end users."""
    return answer.model_copy(update={"rejected_reason": None}) if answer is not None else None


def released_view(job: Job, review: Review | None, *, hold: bool | None = None) -> ReleasedResult:
    """What a user may see, as a pure function. Anything unclear is held back."""
    hold = get_settings().review_hold_flagged if hold is None else hold
    base = {"job_id": job.job_id, "workflow": job.workflow}

    if job.status in ("queued", "running"):
        return ReleasedResult(status="running", notice=NOTICES["running"], **base)
    state = job.result
    if job.status != "completed" or state is None or state.status != "completed":
        return ReleasedResult(status="failed", notice=NOTICES["failed"], **base)

    content = {
        "legal_answer": _public(state.legal_answer),
        "document_answer": _public(state.document_answer),
        "summary": state.summary,
        "recommendations": list(state.recommendations),
        "warnings": list(state.warnings),
    }
    if not state.needs_human_review:
        return ReleasedResult(status="released", **base, **content)

    decided = review.status if review is not None else "pending"  # a missing record counts as pending
    if decided == "pending":
        if hold:
            return ReleasedResult(status="pending_review", notice=NOTICES["pending_review"], **base)
        return ReleasedResult(status="released", notice=NOTICES["flagged"], **base, **content)
    if decided == "rejected":
        return ReleasedResult(
            status="rejected", notice=NOTICES["rejected"], reviewed=True, reviewer_note=review.note, **base
        )
    if (
        decided == "modified"
        and job.workflow == "full_analysis"
        and review.replacement_text
        and state.summary is not None
    ):
        edited = state.summary.model_copy(update={"overview": review.replacement_text, "overview_source": "reviewer"})
        content["summary"] = edited.model_copy(update={"markdown": render_markdown(edited)})
    return ReleasedResult(status="released", reviewed=True, reviewer_note=review.note, **base, **content)