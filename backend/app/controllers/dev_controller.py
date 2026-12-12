"""Restricted development API controller."""

from fastapi import HTTPException, Response

from app.core.security import Actor
from app.human_review.review_service import ReviewService
from app.orchestration.orchestrator import Orchestrator
from app.orchestration.task_manager import Job
from app.schemas.dev import (
    SeededJob,
    SyntheticWorkflow,
)
from app.services.dev_service import (
    DevelopmentError,
    DevelopmentJobStore,
    DevelopmentService,
)


class DevelopmentController:
    """Coordinate development-only HTTP responses."""

    def __init__(
        self,
        service: DevelopmentService,
    ) -> None:
        self._service = service

    @staticmethod
    def _translate_error(
        exc: DevelopmentError,
    ) -> HTTPException:
        return HTTPException(
            status_code=exc.status,
            detail=exc.message,
            headers={
                "Cache-Control": "no-store",
            },
        )

    async def seed_flagged_job(
        self,
        *,
        response: Response,
        workflow: SyntheticWorkflow,
        actor: Actor,
        job_store: DevelopmentJobStore,
        reviews: ReviewService,
    ) -> SeededJob:
        """Return a synthetic flagged job response."""

        response.headers["Cache-Control"] = "no-store"

        try:
            return await self._service.seed_flagged_job(
                workflow=workflow,
                actor=actor,
                job_store=job_store,
                reviews=reviews,
            )

        except DevelopmentError as exc:
            raise self._translate_error(exc) from None

    async def get_full_job(
        self,
        *,
        response: Response,
        job_id: str,
        actor: Actor,
        orchestrator: Orchestrator,
    ) -> Job:
        """Return restricted job diagnostics."""

        response.headers["Cache-Control"] = "no-store"

        try:
            return await self._service.get_full_job(
                job_id=job_id,
                actor=actor,
                orchestrator=orchestrator,
            )

        except DevelopmentError as exc:
            raise self._translate_error(exc) from None