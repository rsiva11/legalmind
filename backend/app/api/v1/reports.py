"""Authorized contract report retrieval and export routes."""

from fastapi import (
    APIRouter,
    Depends,
    Path,
    Response,
)

from app.controllers.report_controller import ReportController
from app.core.roles import ADMIN, USER
from app.core.security import Actor, require_role
from app.dependencies import (
    get_document_service,
    get_orchestrator,
)
from app.human_review.release import ReleasedResult
from app.orchestration.orchestrator import Orchestrator
from app.services.document_service import DocumentService
from app.services.report_application_service import (
    ReportApplicationService,
)
from app.services.report_service import ReportService


router = APIRouter()

_reports = ReportService()

JOB_ID = Path(
    ...,
    pattern=r"^[a-f0-9]{32}$",
    description="The full_analysis job ID",
)


def get_report_controller(
    orchestrator: Orchestrator = Depends(
        get_orchestrator,
    ),
    documents: DocumentService = Depends(
        get_document_service,
    ),
) -> ReportController:
    """Construct the report controller with its dependencies."""

    service = ReportApplicationService(
        orchestrator=orchestrator,
        documents=documents,
        renderer=_reports,
    )

    return ReportController(service)


@router.get(
    "/{job_id}",
    response_model=ReleasedResult,
)
async def get_report_json(
    response: Response,
    job_id: str = JOB_ID,
    actor: Actor = Depends(require_role(USER, ADMIN)),
    controller: ReportController = Depends(
        get_report_controller,
    ),
) -> ReleasedResult:
    """Retrieve the released contract report as JSON."""

    return await controller.get_json(
        response=response,
        job_id=job_id,
        actor=actor,
    )


@router.get(
    "/{job_id}/markdown",
    response_class=Response,
    responses={
        200: {
            "description": "Released Markdown report",
            "content": {
                "text/markdown": {
                    "schema": {
                        "type": "string",
                    },
                },
            },
        },
    },
)
async def download_report_markdown(
    job_id: str = JOB_ID,
    actor: Actor = Depends(require_role(USER, ADMIN)),
    controller: ReportController = Depends(
        get_report_controller,
    ),
) -> Response:
    """Download the released contract report as Markdown."""

    return await controller.download_markdown(
        job_id=job_id,
        actor=actor,
    )


@router.get(
    "/{job_id}/pdf",
    response_class=Response,
    responses={
        200: {
            "description": "Released contract intelligence PDF",
            "content": {
                "application/pdf": {
                    "schema": {
                        "type": "string",
                        "format": "binary",
                    },
                },
            },
        },
    },
)
async def download_report_pdf(
    job_id: str = JOB_ID,
    actor: Actor = Depends(require_role(USER, ADMIN)),
    controller: ReportController = Depends(
        get_report_controller,
    ),
) -> Response:
    """Download the released contract intelligence PDF."""

    return await controller.download_pdf(
        job_id=job_id,
        actor=actor,
    )