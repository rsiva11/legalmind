from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from pydantic import BaseModel, Field

from app.core.security import Actor, require_role
from app.dependencies import (
    get_approval_service,
    get_escalation_service,
    get_orchestrator,
    get_review_service,
)
from app.human_review.approval_service import ApprovalService, Decision, DecisionError
from app.human_review.escalation import EscalationError, EscalationService
from app.human_review.review_rules import allowed_decisions
from app.human_review.review_service import ReviewService
from app.orchestration.orchestrator import Orchestrator
from app.orchestration.task_manager import Job
from app.schemas.review import Review

router = APIRouter()

REVIEW_ID = Path(..., pattern=r"^[a-f0-9]{32}$", description="The review id (equal to the job id)")
_HTTP = {"not_found": 404, "already_decided": 409, "already_senior": 409}


class ReviewDetail(BaseModel):
    review: Review
    job: Job | None = None  # the full stored job: reviewers only
    allowed_decisions: list[str]


class EscalateRequest(BaseModel):
    code: str = Field("manual_escalation", max_length=60)


@router.get("/queue", response_model=list[Review])
async def queue(
    limit: int = Query(50, ge=1, le=200),
    actor: Actor = Depends(require_role("reviewer", "senior")),
    reviews: ReviewService = Depends(get_review_service),
):
    """Pending reviews: high priority first, then oldest first."""
    return await reviews.queue(limit)


@router.get("/overdue", response_model=list[Review])
async def list_overdue_reviews(
    limit: int = Query(50, ge=1, le=200),
    actor: Actor = Depends(require_role("reviewer", "senior")),
    escalations: EscalationService = Depends(get_escalation_service),
):
    """Pending reviews that have passed their SLA deadline."""
    return await escalations.list_overdue(limit)


@router.post("/escalate-overdue", response_model=list[Review])
async def escalate_overdue_reviews(
    actor: Actor = Depends(require_role("reviewer", "senior")),
    escalations: EscalationService = Depends(get_escalation_service),
):
    """Escalate all overdue reviewer-level reviews to senior level."""
    return await escalations.escalate_overdue(actor.actor_id)


@router.get("/{review_id}", response_model=ReviewDetail)
async def detail(
    response: Response,
    review_id: str = REVIEW_ID,
    actor: Actor = Depends(require_role("reviewer", "senior")),
    reviews: ReviewService = Depends(get_review_service),
    orchestrator: Orchestrator = Depends(get_orchestrator),
):
    review = await reviews.get(review_id)
    if review is None:
        raise HTTPException(status_code=404, detail="Review not found")
    job = await orchestrator.get_job(review.job_id)
    response.headers["Cache-Control"] = "no-store"
    return ReviewDetail(review=review, job=job, allowed_decisions=sorted(allowed_decisions(review.workflow)))


@router.post("/{review_id}/decision", response_model=Review)
async def decide(
    body: Decision,
    review_id: str = REVIEW_ID,
    actor: Actor = Depends(require_role("reviewer", "senior")),
    approvals: ApprovalService = Depends(get_approval_service),
):
    """Approve, reject (note required) or modify (analysis reports only; replacement text required)."""
    try:
        return await approvals.decide(review_id, actor.actor_id, body)
    except DecisionError as exc:
        raise HTTPException(status_code=_HTTP.get(exc.code, 422), detail=exc.message) from None


@router.post("/{review_id}/escalate", response_model=Review)
async def escalate_review(
    body: EscalateRequest = EscalateRequest(),
    review_id: str = REVIEW_ID,
    actor: Actor = Depends(require_role("reviewer", "senior")),
    escalations: EscalationService = Depends(get_escalation_service),
):
    """Escalate a pending reviewer-level review to senior level."""
    try:
        return await escalations.escalate(review_id, actor.actor_id, code=body.code)
    except EscalationError as exc:
        raise HTTPException(status_code=_HTTP.get(exc.code, 422), detail=exc.message) from None