"""Contract analysis API routes."""

from fastapi import (
    APIRouter,
    Depends,
    Path,
    Response,
    status,
)

from app.controllers.analysis_controller import (
    AnalysisController,
)
from app.core.roles import ADMIN, USER
from app.core.security import Actor, require_role
from app.dependencies import (
    get_document_service,
    get_orchestrator,
)
from app.human_review.release import ReleasedResult
from app.orchestration.orchestrator import (
    Orchestrator,
    Submission,
)
from app.orchestration.state import WorkflowRequest
from app.services.analysis_service import AnalysisService
from app.services.document_service import DocumentService

router = APIRouter()

JOB_ID = Path(
    ...,
    pattern=r"^[a-f0-9]{32}$",
    description="The job ID returned during submission",
)


@router.post(
    "/jobs",
    response_model=Submission,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_job(
    body: WorkflowRequest,
    actor: Actor = Depends(require_role(USER, ADMIN)),
    orchestrator: Orchestrator = Depends(
        get_orchestrator,
    ),
    documents: DocumentService = Depends(
        get_document_service,
    ),
) -> Submission:
    """Submit an authorized background analysis job."""

    service = AnalysisService(
        orchestrator=orchestrator,
        documents=documents,
    )

    return await AnalysisController(service).create_job(
        body=body,
        actor=actor,
    )


@router.get(
    "/jobs/{job_id}",
    response_model=ReleasedResult,
)
async def get_job_result(
    response: Response,
    job_id: str = JOB_ID,
    actor: Actor = Depends(require_role(USER, ADMIN)),
    orchestrator: Orchestrator = Depends(
        get_orchestrator,
    ),
) -> ReleasedResult:
    """Retrieve an authorized analysis result."""

    service = AnalysisService(
        orchestrator=orchestrator,
    )

    return await AnalysisController(service).get_job_result(
        response=response,
        job_id=job_id,
        actor=actor,
    )