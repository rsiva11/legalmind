"""Compliance assessment request and response controller."""

from fastapi import HTTPException, Response

from app.agents.compliance.schemas import ComplianceReport
from app.core.security import Actor
from app.services.assessment_service import (
    AssessmentError,
    AssessmentService,
)
from app.services.document_service import DocumentAccessError


class ComplianceController:
    """Coordinate compliance assessment API responses."""

    def __init__(
        self,
        service: AssessmentService,
    ) -> None:
        self._service = service

    async def get_report(
        self,
        *,
        response: Response,
        job_id: str,
        actor: Actor,
        finding_status: str | None = None,
    ) -> ComplianceReport:
        """Return an authorized compliance report."""

        try:
            report = await self._service.get_compliance_report(
                job_id=job_id,
                actor=actor,
                finding_status=finding_status,
            )

        except (
            AssessmentError,
            DocumentAccessError,
        ) as exc:
            raise HTTPException(
                status_code=exc.status,
                detail=exc.message,
                headers={
                    "Cache-Control": "no-store",
                },
            ) from None

        response.headers["Cache-Control"] = "no-store"

        return report