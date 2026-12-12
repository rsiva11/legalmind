"""Contract analysis application service."""

from app.core.security import Actor
from app.human_review.release import ReleasedResult
from app.orchestration.orchestrator import (
    Orchestrator,
    Submission,
)
from app.orchestration.state import WorkflowRequest
from app.services.document_service import DocumentService


DOCUMENT_MODES = frozenset(
    {
        "document_qa",
        "full_analysis",
    }
)


class AnalysisService:
    """Coordinate document-aware legal analysis workflows."""

    def __init__(
        self,
        orchestrator: Orchestrator,
        documents: DocumentService | None = None,
    ) -> None:
        self._orchestrator = orchestrator
        self._documents = documents

    async def submit(
        self,
        *,
        request: WorkflowRequest,
        actor: Actor,
    ) -> Submission:
        """Validate document readiness and submit a job."""

        withheld_count = 0

        if (
            request.document_id is not None
            and request.mode in DOCUMENT_MODES
        ):
            if self._documents is None:
                raise RuntimeError(
                    "Document service is not configured",
                )

            record = await self._documents.require_ready(
                request.document_id,
                actor,
            )

            withheld_count = record.withheld_count

        return await self._orchestrator.submit(
            request,
            document_withheld_count=withheld_count,
            initiator_id=actor.actor_id,
        )

    async def get_result(
        self,
        *,
        job_id: str,
        actor: Actor,
    ) -> ReleasedResult | None:
        """Retrieve an authorized and release-safe result."""

        return await self._orchestrator.get_authorized_result(
            job_id,
            actor,
        )