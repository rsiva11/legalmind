"""Restricted synthetic data and development diagnostic service."""

from typing import Protocol

from app.agents.legal_assistant.schemas import LegalAnswer
from app.agents.summary.schemas import SummaryReport
from app.business_logic.escalation_rules import MESSAGES
from app.business_logic.recommendation_engine import (
    Recommendation,
)
from app.config import get_settings
from app.core.roles import ADMIN
from app.core.security import Actor
from app.human_review.review_service import ReviewService
from app.orchestration.orchestrator import Orchestrator
from app.orchestration.router import route
from app.orchestration.state import (
    WorkflowRequest,
    WorkflowState,
)
from app.orchestration.task_manager import Job
from app.schemas.dev import (
    SeededJob,
    SyntheticWorkflow,
)
from app.utils.time_utils import utc_now


SYNTHETIC = (
    "SYNTHETIC TEST DATA. Not a real analysis. "
    "Created by a development endpoint."
)


class DevelopmentError(Exception):
    """Safe development operation error."""

    def __init__(
        self,
        status: int,
        message: str,
    ) -> None:
        super().__init__(message)

        self.status = status
        self.message = message


class DevelopmentJobStore(Protocol):
    """Required synthetic job persistence interface."""

    async def save(
        self,
        job_id: str,
        document: dict,
    ) -> None:
        ...


def synthetic_flagged_job(
    workflow: SyntheticWorkflow,
) -> Job:
    """Construct synthetic review data without LLM calls."""

    if workflow == "full_analysis":
        request = WorkflowRequest(
            document_id="synthetic-document",
            mode="full_analysis",
        )

        codes = [
            "verification_failed",
            "items_withheld",
        ]

    elif workflow == "legal_question":
        request = WorkflowRequest(
            question=(
                "SYNTHETIC question about a notice period"
            ),
        )

        codes = [
            "suspicious_document_content",
        ]

    else:
        raise DevelopmentError(
            422,
            "Unsupported synthetic workflow",
        )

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


class DevelopmentService:
    """Coordinate development-only diagnostic operations."""

    @staticmethod
    def _authorize(
        actor: Actor,
    ) -> None:
        """Enforce environment and administrator restrictions."""

        settings = get_settings()

        if (
            settings.app_env != "development"
            or not settings.enable_dev_endpoints
        ):
            raise DevelopmentError(
                404,
                "Not found",
            )

        if actor.role != ADMIN:
            raise DevelopmentError(
                403,
                "Administrator access required",
            )

    async def seed_flagged_job(
        self,
        *,
        workflow: SyntheticWorkflow,
        actor: Actor,
        job_store: DevelopmentJobStore,
        reviews: ReviewService,
    ) -> SeededJob:
        """Create a synthetic flagged analysis and review."""

        self._authorize(actor)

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
            raise DevelopmentError(
                500,
                "Could not open the review",
            )

        return SeededJob(
            job_id=job.job_id,
            review_id=review.review_id,
            workflow=workflow,
            note=SYNTHETIC,
        )

    async def get_full_job(
        self,
        *,
        job_id: str,
        actor: Actor,
        orchestrator: Orchestrator,
    ) -> Job:
        """Retrieve a complete job for development diagnostics."""

        self._authorize(actor)

        job = await orchestrator.get_job(job_id)

        if job is None:
            raise DevelopmentError(
                404,
                "Job not found",
            )

        return job