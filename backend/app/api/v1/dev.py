
"""Restricted development and synthetic testing endpoints."""

from typing import Literal

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Path,
)
from pydantic import BaseModel

from app.agents.legal_assistant.schemas import LegalAnswer
from app.agents.summary.schemas import SummaryReport
from app.business_logic.escalation_rules import MESSAGES
from app.business_logic.recommendation_engine import Recommendation
from app.core.roles import ADMIN
from app.core.security import Actor, require_role
from app.dependencies import (
    get_job_store,
    get_orchestrator,
    get_review_service,
)
from app.human_review.review_service import ReviewService
from app.orchestration.router import route
from app.orchestration.state import (
    WorkflowRequest,
    WorkflowState,
)
from app.orchestration.task_manager import Job
from app.utils.time_utils import utc_now

router = APIRouter()

SYNTHETIC = (
    "SYNTHETIC TEST DATA. Not a real analysis. "
    "Created by a development endpoint."
)


class SeededJob(BaseModel):
    job_id: str
    review_id: str
    workflow: str
    note: str


def synthetic_flagged_job(
    workflow: str,
) -> Job:
    """Create synthetic data for review lifecycle testing."""

    if workflow == "full_analysis":
        request = WorkflowRequest(
            document_id="synthetic-document",
            mode="full_analysis",
        )

        codes = [
            "verification_failed",
            "items_withheld",
        ]

    else:
        request = WorkflowRequest(
            question=(
                "SYNTHETIC question about a notice period"
            ),
        )

        codes = [
            "suspicious_document_content",
        ]

    state = WorkflowState.start(
        request,
        route(request),
    )

    state.needs_human_review = True
    state.review_codes = codes

    state.review_reasons = [
        MESSAGES[code]
        for code in codes
    ]

    state.warnings = [
        "SYNTHETIC warning",
    ]

    if workflow == "full_analysis":
        overview = (
            "SYNTHETIC TEST OVERVIEW. "
            "Not a real analysis."
        )

        state.summary = SummaryReport(
            document_id="synthetic-document",
            status="ok_with_gaps",
            verification_result="pass_with_warnings",
            overview=overview,
            overview_source="template",
            key_facts=[],
            compliance=[],
            risk=None,
            suggestions=[],
            could_not_confirm=[
                "SYNTHETIC gap",
            ],
            disclaimer=SYNTHETIC,
            markdown=f"## Overview\n{overview}",
        )

        state.recommendations = [
            Recommendation(
                code="items_withheld",
                text="SYNTHETIC recommendation.",
                source="review",
            ),
        ]

    else:
        state.legal_answer = LegalAnswer(
            answer=(
                "SYNTHETIC TEST ANSWER. "
                "Not real legal information."
            ),
            disclaimer=SYNTHETIC,
        )

    state.complete()

    now = utc_now()

    return Job(
        job_id=state.request_id,
        workflow=workflow,
        document_id=state.document_id,
        status="completed",
        created_at=now,
        started_at=now,
        finished_at=now,
        result=state,
    )


@router.post(
    "/flagged-job",
    response_model=SeededJob,
    status_code=201,
)
async def seed_flagged_job(
    workflow: Literal[
        "full_analysis",
        "legal_question",
    ] = "full_analysis",
    actor: Actor = Depends(require_role(ADMIN)),
    job_store=Depends(get_job_store),
    reviews: ReviewService = Depends(
        get_review_service
    ),
):
    """Create a synthetic flagged job without LLM calls."""

    job = synthetic_flagged_job(workflow)

    job.initiator_id = actor.actor_id

    if job.result is not None:
        job.result.initiator_id = actor.actor_id

    await job_store.save(
        job.job_id,
        job.model_dump(mode="json"),
    )

    review = await reviews.ensure_review(job)

    if review is None:
        raise HTTPException(
            status_code=500,
            detail="Could not open the review",
        )

    return SeededJob(
        job_id=job.job_id,
        review_id=review.review_id,
        workflow=workflow,
        note=SYNTHETIC,
    )


@router.get(
    "/jobs/{job_id}",
    response_model=Job,
)
async def full_job(
    job_id: str = Path(
        ...,
        pattern=r"^[a-f0-9]{32}$",
    ),
    actor: Actor = Depends(require_role(ADMIN)),
    orchestrator=Depends(get_orchestrator),
):
    """Retrieve a complete job for development diagnostics."""

    job = await orchestrator.get_job(job_id)

    if job is None:
        raise HTTPException(
            status_code=404,
            detail="Job not found",
        )

    return job
