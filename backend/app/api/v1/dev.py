"""Restricted development and synthetic diagnostic API routes."""

from fastapi import (
    APIRouter,
    Depends,
    Path,
    Response,
    status,
)

from app.controllers.dev_controller import (
    DevelopmentController,
)
from app.core.roles import ADMIN
from app.core.security import Actor, require_role
from app.dependencies import (
    get_job_store,
    get_orchestrator,
    get_review_service,
)
from app.human_review.review_service import ReviewService
from app.orchestration.orchestrator import Orchestrator
from app.orchestration.task_manager import Job
from app.schemas.dev import (
    SeededJob,
    SyntheticWorkflow,
)
from app.services.dev_service import (
    DevelopmentJobStore,
    DevelopmentService,
    SYNTHETIC as SYNTHETIC,
    synthetic_flagged_job as synthetic_flagged_job,
)


router = APIRouter()


def get_development_controller() -> DevelopmentController:
    """Provide the development operation controller."""

    return DevelopmentController(
        DevelopmentService(),
    )


@router.post(
    "/flagged-job",
    response_model=SeededJob,
    status_code=status.HTTP_201_CREATED,
)
async def seed_flagged_job(
    response: Response,
    workflow: SyntheticWorkflow = "full_analysis",
    actor: Actor = Depends(require_role(ADMIN)),
    job_store: DevelopmentJobStore = Depends(
        get_job_store,
    ),
    reviews: ReviewService = Depends(
        get_review_service,
    ),
    controller: DevelopmentController = Depends(
        get_development_controller,
    ),
) -> SeededJob:
    """Create a synthetic flagged job without LLM calls."""

    return await controller.seed_flagged_job(
        response=response,
        workflow=workflow,
        actor=actor,
        job_store=job_store,
        reviews=reviews,
    )


@router.get(
    "/jobs/{job_id}",
    response_model=Job,
)
async def full_job(
    response: Response,
    job_id: str = Path(
        ...,
        pattern=r"^[a-f0-9]{32}$",
    ),
    actor: Actor = Depends(require_role(ADMIN)),
    orchestrator: Orchestrator = Depends(
        get_orchestrator,
    ),
    controller: DevelopmentController = Depends(
        get_development_controller,
    ),
) -> Job:
    """Retrieve a complete job for development diagnostics."""

    return await controller.get_full_job(
        response=response,
        job_id=job_id,
        actor=actor,
        orchestrator=orchestrator,
    )