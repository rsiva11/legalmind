"""Authorized compliance assessment API routes."""

from fastapi import (
    APIRouter,
    Depends,
    Path,
    Query,
    Response,
)

from app.agents.compliance.schemas import ComplianceReport
from app.controllers.compliance_controller import (
    ComplianceController,
)
from app.core.roles import ADMIN, USER
from app.core.security import Actor, require_role
from app.dependencies import (
    get_document_service,
    get_orchestrator,
)
from app.orchestration.orchestrator import Orchestrator
from app.services.assessment_service import AssessmentService
from app.services.document_service import DocumentService


router = APIRouter()

JOB_ID = Path(
    ...,
    pattern=r"^[a-f0-9]{32}$",
    description="The full_analysis job ID",
)


@router.get(
    "/{job_id}",
    response_model=ComplianceReport,
)
async def get_compliance_report(
    response: Response,
    job_id: str = JOB_ID,
    status: str | None = Query(
        None,
        description="Optional finding status filter",
    ),
    actor: Actor = Depends(require_role(USER, ADMIN)),
    orchestrator: Orchestrator = Depends(
        get_orchestrator,
    ),
    documents: DocumentService = Depends(
        get_document_service,
    ),
) -> ComplianceReport:
    """Return an authorized, released compliance assessment."""

    service = AssessmentService(
        orchestrator=orchestrator,
        documents=documents,
    )

    return await ComplianceController(
        service,
    ).get_report(
        response=response,
        job_id=job_id,
        actor=actor,
        finding_status=status,
    )