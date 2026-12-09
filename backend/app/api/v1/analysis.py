
"""Contract analysis job submission and result retrieval."""

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Path,
    Response,
)

from app.core.roles import ADMIN, USER
from app.core.security import Actor, require_role
from app.dependencies import (
    get_document_service,
    get_orchestrator,
)
from app.guardrails.result import GuardrailBlocked
from app.human_review.release import ReleasedResult
from app.orchestration.orchestrator import (
    Orchestrator,
    Submission,
)
from app.orchestration.router import RoutingError
from app.orchestration.state import WorkflowRequest
from app.services.document_service import (
    DocumentAccessError,
    DocumentService,
)

router = APIRouter()

JOB_ID = Path(
    ...,
    pattern=r"^[a-f0-9]{32}$",
    description="The job ID returned during submission",
)

DOCUMENT_MODES = (
    "document_qa",
    "full_analysis",
)


@router.post(
    "/jobs",
    response_model=Submission,
    status_code=202,
)
async def create_job(
    body: WorkflowRequest,
    actor: Actor = Depends(require_role(USER, ADMIN)),
    orchestrator: Orchestrator = Depends(
        get_orchestrator
    ),
    documents: DocumentService = Depends(
        get_document_service
    ),
):
    """Submit an authorized background analysis job."""

    withheld = 0

    if (
        body.document_id is not None
        and body.mode in DOCUMENT_MODES
    ):
        try:
            record = await documents.require_ready(
                body.document_id,
                actor,
            )
        except DocumentAccessError as exc:
            raise HTTPException(
                status_code=exc.status,
                detail=exc.message,
            ) from None

        withheld = record.withheld_count

    try:
        return await orchestrator.submit(
            body,
            document_withheld_count=withheld,
            initiator_id=actor.actor_id,
        )

    except GuardrailBlocked as exc:
        raise HTTPException(
            status_code=400,
            detail=exc.message,
        ) from None

    except RoutingError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from None


@router.get(
    "/jobs/{job_id}",
    response_model=ReleasedResult,
)
async def get_job_result(
    response: Response,
    job_id: str = JOB_ID,
    actor: Actor = Depends(require_role(USER, ADMIN)),
    orchestrator: Orchestrator = Depends(
        get_orchestrator
    ),
):
    """Return an authorized result subject to release controls."""

    result = await orchestrator.get_authorized_result(
        job_id,
        actor,
    )

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Job not found",
            headers={
                "Cache-Control": "no-store",
            },
        )

    response.headers["Cache-Control"] = "no-store"

    return result
