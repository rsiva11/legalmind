"""Authorized risk assessment API routes."""

from fastapi import (
    APIRouter,
    Depends,
    Path,
    Query,
    Response,
)

from app.agents.risk.schemas import RiskReport
from app.controllers.risk_controller import RiskController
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
    response_model=RiskReport,
)
async def get_risk_report(
    response: Response,
    job_id: str = JOB_ID,
    category: str | None = Query(
        None,
        description="Optional risk category filter",
    ),
    actor: Actor = Depends(require_role(USER, ADMIN)),
    orchestrator: Orchestrator = Depends(
        get_orchestrator,
    ),
    documents: DocumentService = Depends(
        get_document_service,
    ),
) -> RiskReport:
    """Return an authorized, released risk assessment."""

    service = AssessmentService(
        orchestrator=orchestrator,
        documents=documents,
    )

    return await RiskController(
        service,
    ).get_report(
        response=response,
        job_id=job_id,
        actor=actor,
        category=category,
    )