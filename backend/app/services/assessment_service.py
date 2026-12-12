"""Authorized compliance and risk assessment operations."""

from typing import Literal

from app.agents.compliance.schemas import ComplianceReport
from app.agents.risk.schemas import RiskReport
from app.core.security import Actor
from app.human_review.report_safety import (
    released_compliance,
    released_risk,
)
from app.orchestration.orchestrator import Orchestrator
from app.orchestration.task_manager import Job
from app.services.document_service import DocumentService


AssessmentType = Literal["compliance", "risk"]


class AssessmentError(Exception):
    """Safe assessment retrieval error."""

    def __init__(
        self,
        status: int,
        message: str,
    ) -> None:
        super().__init__(message)

        self.status = status
        self.message = message


class AssessmentService:
    """Coordinate authorized legal assessment retrieval."""

    def __init__(
        self,
        orchestrator: Orchestrator,
        documents: DocumentService,
    ) -> None:
        self._orchestrator = orchestrator
        self._documents = documents

    async def _load_released_job(
        self,
        *,
        job_id: str,
        actor: Actor,
        assessment: AssessmentType,
    ) -> Job:
        """Validate ownership, workflow and release status."""

        report_name = assessment.capitalize()

        job = await self._orchestrator.get_authorized_job(
            job_id,
            actor,
        )

        if job is None:
            raise AssessmentError(
                404,
                "Job not found",
            )

        if job.workflow != "full_analysis":
            raise AssessmentError(
                404,
                f"{report_name} report not available",
            )

        if job.document_id:
            await self._documents.get(
                job.document_id,
                actor,
            )

        released = (
            await self._orchestrator.get_authorized_result(
                job_id,
                actor,
            )
        )

        if released is None:
            raise AssessmentError(
                404,
                "Job not found",
            )

        if released.status != "released":
            raise AssessmentError(
                409,
                released.notice
                or f"{report_name} report is not released yet",
            )

        if job.result is None:
            raise AssessmentError(
                404,
                f"{report_name} report not available",
            )

        return job

    async def get_compliance_report(
        self,
        *,
        job_id: str,
        actor: Actor,
        finding_status: str | None = None,
    ) -> ComplianceReport:
        """Return a release-safe compliance assessment."""

        job = await self._load_released_job(
            job_id=job_id,
            actor=actor,
            assessment="compliance",
        )

        result = job.result

        if result is None or result.compliance is None:
            raise AssessmentError(
                404,
                "Compliance report not available",
            )

        report = released_compliance(result)

        if report is None:
            raise AssessmentError(
                404,
                "Report not available",
            )

        if finding_status:
            report = report.model_copy(
                update={
                    "findings": [
                        finding
                        for finding in report.findings
                        if finding.status == finding_status
                    ],
                },
            )

        return report

    async def get_risk_report(
        self,
        *,
        job_id: str,
        actor: Actor,
        category: str | None = None,
    ) -> RiskReport:
        """Return a release-safe risk assessment."""

        job = await self._load_released_job(
            job_id=job_id,
            actor=actor,
            assessment="risk",
        )

        result = job.result

        if result is None or result.risk is None:
            raise AssessmentError(
                404,
                "Risk report not available",
            )

        report = released_risk(result)

        if report is None:
            raise AssessmentError(
                404,
                "Report not available",
            )

        if category:
            report = report.model_copy(
                update={
                    "findings": [
                        finding
                        for finding in report.findings
                        if finding.category == category
                    ],
                },
            )

        return report