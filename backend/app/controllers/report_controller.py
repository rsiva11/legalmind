"""Contract report request and response controller."""

from fastapi import HTTPException, Response

from app.core.security import Actor
from app.human_review.release import ReleasedResult
from app.services.document_service import DocumentAccessError
from app.services.report_application_service import (
    ReportApplicationService,
)
from app.services.report_service import ReportNotReadyError


class ReportController:
    """Coordinate secure contract report API responses."""

    def __init__(
        self,
        service: ReportApplicationService,
    ) -> None:
        self._service = service

    @staticmethod
    def _translate_error(
        exc: DocumentAccessError | ReportNotReadyError,
    ) -> HTTPException:
        """Translate safe application errors into HTTP errors."""

        return HTTPException(
            status_code=exc.status,
            detail=exc.message,
            headers={
                "Cache-Control": "no-store",
            },
        )

    @staticmethod
    def _download_headers(
        job_id: str,
        extension: str,
    ) -> dict[str, str]:
        """Construct secure report download headers."""

        filename = (
            f"legalmind-report-{job_id}.{extension}"
        )

        return {
            "Content-Disposition": (
                f'attachment; filename="{filename}"'
            ),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        }

    async def get_json(
        self,
        *,
        response: Response,
        job_id: str,
        actor: Actor,
    ) -> ReleasedResult:
        """Return an authorized JSON report."""

        response.headers["Cache-Control"] = "no-store"

        try:
            return await self._service.get_json(
                job_id=job_id,
                actor=actor,
            )

        except (
            DocumentAccessError,
            ReportNotReadyError,
        ) as exc:
            raise self._translate_error(exc) from None

    async def download_markdown(
        self,
        *,
        job_id: str,
        actor: Actor,
    ) -> Response:
        """Return an authorized Markdown attachment."""

        try:
            content = await self._service.generate_markdown(
                job_id=job_id,
                actor=actor,
            )

        except (
            DocumentAccessError,
            ReportNotReadyError,
        ) as exc:
            raise self._translate_error(exc) from None

        return Response(
            content=content,
            media_type="text/markdown; charset=utf-8",
            headers=self._download_headers(
                job_id,
                "md",
            ),
        )

    async def download_pdf(
        self,
        *,
        job_id: str,
        actor: Actor,
    ) -> Response:
        """Return an authorized contract intelligence PDF."""

        try:
            content = await self._service.generate_pdf(
                job_id=job_id,
                actor=actor,
            )

        except (
            DocumentAccessError,
            ReportNotReadyError,
        ) as exc:
            raise self._translate_error(exc) from None

        return Response(
            content=content,
            media_type="application/pdf",
            headers=self._download_headers(
                job_id,
                "pdf",
            ),
        )