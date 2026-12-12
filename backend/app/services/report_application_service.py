"""Authorized contract report retrieval and export service."""

from dataclasses import dataclass

from starlette.concurrency import run_in_threadpool

from app.agents.compliance.schemas import ComplianceReport
from app.agents.risk.schemas import RiskReport
from app.core.security import Actor
from app.human_review.release import ReleasedResult
from app.human_review.report_safety import (
    released_compliance,
    released_risk,
)
from app.orchestration.orchestrator import Orchestrator
from app.services.document_service import DocumentService
from app.services.report_service import (
    ReportNotReadyError,
    ReportService,
)


@dataclass(frozen=True, slots=True)
class ReportBundle:
    """Authorized and verification-filtered report content."""

    released: ReleasedResult
    document_name: str | None
    compliance: ComplianceReport | None
    risks: RiskReport | None


class ReportApplicationService:
    """Coordinate authorized report retrieval and generation."""

    def __init__(
        self,
        orchestrator: Orchestrator,
        documents: DocumentService,
        renderer: ReportService,
    ) -> None:
        self._orchestrator = orchestrator
        self._documents = documents
        self._renderer = renderer

    async def _load_bundle(
        self,
        *,
        job_id: str,
        actor: Actor,
    ) -> ReportBundle:
        """Authorize report access before loading content."""

        job = await self._orchestrator.get_authorized_job(
            job_id,
            actor,
        )

        if job is None:
            raise ReportNotReadyError(
                404,
                "Job not found",
            )

        if job.workflow != "full_analysis":
            raise ReportNotReadyError(
                404,
                "Contract report not available",
            )

        document_name = None

        if job.document_id:
            document = await self._documents.get(
                job.document_id,
                actor,
            )

            document_name = document.original_filename

        released = (
            await self._orchestrator.get_authorized_result(
                job_id,
                actor,
            )
        )

        checked = self._renderer.ensure_released(
            released,
        )

        return ReportBundle(
            released=checked,
            document_name=document_name,
            compliance=released_compliance(job.result),
            risks=released_risk(job.result),
        )

    async def get_json(
        self,
        *,
        job_id: str,
        actor: Actor,
    ) -> ReleasedResult:
        """Retrieve a released contract intelligence report."""

        bundle = await self._load_bundle(
            job_id=job_id,
            actor=actor,
        )

        return bundle.released

    async def generate_markdown(
        self,
        *,
        job_id: str,
        actor: Actor,
    ) -> str:
        """Generate a verification-filtered Markdown report."""

        bundle = await self._load_bundle(
            job_id=job_id,
            actor=actor,
        )

        return await run_in_threadpool(
            self._renderer.to_markdown,
            bundle.released,
            compliance=bundle.compliance,
            risks=bundle.risks,
        )

    async def generate_pdf(
        self,
        *,
        job_id: str,
        actor: Actor,
    ) -> bytes:
        """Generate a PDF without blocking the API event loop."""

        bundle = await self._load_bundle(
            job_id=job_id,
            actor=actor,
        )

        return await run_in_threadpool(
            self._renderer.to_pdf,
            bundle.released,
            document_name=bundle.document_name,
            compliance=bundle.compliance,
            risks=bundle.risks,
        )