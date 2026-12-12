"""Contract analysis request and response controller."""

from fastapi import HTTPException, Response, status

from app.core.security import Actor
from app.guardrails.result import GuardrailBlocked
from app.human_review.release import ReleasedResult
from app.orchestration.orchestrator import Submission
from app.orchestration.router import RoutingError
from app.orchestration.state import WorkflowRequest
from app.services.analysis_service import AnalysisService
from app.services.document_service import DocumentAccessError


class AnalysisController:
    """Coordinate authorized analysis requests."""

    def __init__(
        self,
        service: AnalysisService,
    ) -> None:
        self._service = service

    async def create_job(
        self,
        *,
        body: WorkflowRequest,
        actor: Actor,
    ) -> Submission:
        """Submit a validated legal analysis request."""

        try:
            return await self._service.submit(
                request=body,
                actor=actor,
            )

        except DocumentAccessError as exc:
            raise HTTPException(
                status_code=exc.status,
                detail=exc.message,
            ) from None

        except GuardrailBlocked as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=exc.message,
            ) from None

        except RoutingError as exc:
            raise HTTPException(
                status_code=422,
                detail=str(exc),
            ) from None

    async def get_job_result(
        self,
        *,
        response: Response,
        job_id: str,
        actor: Actor,
    ) -> ReleasedResult:
        """Return a release-safe analysis result."""

        result = await self._service.get_result(
            job_id=job_id,
            actor=actor,
        )

        if result is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Job not found",
                headers={
                    "Cache-Control": "no-store",
                },
            )

        response.headers["Cache-Control"] = "no-store"

        return result