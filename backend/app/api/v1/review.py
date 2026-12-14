"""Administrator-only human review API routes."""

from fastapi import (
    APIRouter,
    Depends,
    Path,
    Query,
    Response,
)

from app.controllers.review_controller import ReviewController
from app.core.roles import ADMIN
from app.core.security import Actor, require_role
from app.dependencies import (
    get_approval_service,
    get_audit_service,
    get_document_service,
    get_escalation_service,
    get_orchestrator,
    get_review_service,
)
from app.human_review.approval_service import (
    ApprovalService,
    Decision,
)
from app.human_review.escalation import EscalationService
from app.human_review.review_service import ReviewService
from app.orchestration.orchestrator import Orchestrator
from app.schemas.review import Review
from app.schemas.review_api import (
    EscalateRequest,
    ReviewDetail,
)
from app.services.audit_service import AuditService
from app.services.document_service import DocumentService
from app.services.review_application_service import (
    ReviewApplicationService,
)


router = APIRouter()

_review_application_service = ReviewApplicationService()


REVIEW_ID = Path(
    ...,
    pattern=r"^[a-f0-9]{32}$",
    description="The review ID, equal to the job ID",
)


def get_review_controller() -> ReviewController:
    """Provide a stateless human review controller."""

    return ReviewController(
        _review_application_service,
    )


@router.get(
    "/queue",
    response_model=list[Review],
)
async def queue(
    response: Response,
    limit: int = Query(
        50,
        ge=1,
        le=200,
    ),
    actor: Actor = Depends(
        require_role(ADMIN),
    ),
    reviews: ReviewService = Depends(
        get_review_service,
    ),
    controller: ReviewController = Depends(
        get_review_controller,
    ),
) -> list[Review]:
    """List pending reviews by priority and age."""

    return await controller.queue(
        response=response,
        actor=actor,
        reviews=reviews,
        limit=limit,
    )


@router.get(
    "/overdue",
    response_model=list[Review],
)
async def list_overdue_reviews(
    response: Response,
    limit: int = Query(
        50,
        ge=1,
        le=200,
    ),
    actor: Actor = Depends(
        require_role(ADMIN),
    ),
    escalations: EscalationService = Depends(
        get_escalation_service,
    ),
    controller: ReviewController = Depends(
        get_review_controller,
    ),
) -> list[Review]:
    """List pending reviews past their SLA deadline."""

    return await controller.list_overdue(
        response=response,
        actor=actor,
        escalations=escalations,
        limit=limit,
    )


@router.post(
    "/escalate-overdue",
    response_model=list[Review],
)
async def escalate_overdue_reviews(
    response: Response,
    actor: Actor = Depends(
        require_role(ADMIN),
    ),
    escalations: EscalationService = Depends(
        get_escalation_service,
    ),
    controller: ReviewController = Depends(
        get_review_controller,
    ),
) -> list[Review]:
    """Escalate overdue reviews."""

    return await controller.escalate_overdue(
        response=response,
        actor=actor,
        escalations=escalations,
    )


@router.get(
    "/{review_id}",
    response_model=ReviewDetail,
)
async def detail(
    response: Response,
    review_id: str = REVIEW_ID,
    actor: Actor = Depends(
        require_role(ADMIN),
    ),
    reviews: ReviewService = Depends(
        get_review_service,
    ),
    orchestrator: Orchestrator = Depends(
        get_orchestrator,
    ),
    documents: DocumentService = Depends(
        get_document_service,
    ),
    controller: ReviewController = Depends(
        get_review_controller,
    ),
) -> ReviewDetail:
    """Retrieve restricted review details."""

    return await controller.get_detail(
        response=response,
        review_id=review_id,
        actor=actor,
        reviews=reviews,
        orchestrator=orchestrator,
        documents=documents,
    )


@router.post(
    "/{review_id}/decision",
    response_model=Review,
)
async def decide(
    body: Decision,
    response: Response,
    review_id: str = REVIEW_ID,
    actor: Actor = Depends(
        require_role(ADMIN),
    ),
    approvals: ApprovalService = Depends(
        get_approval_service,
    ),
    reviews: ReviewService = Depends(
        get_review_service,
    ),
    orchestrator: Orchestrator = Depends(
        get_orchestrator,
    ),
    audit: AuditService | None = Depends(
        get_audit_service,
    ),
    controller: ReviewController = Depends(
        get_review_controller,
    ),
) -> Review:
    """Approve, reject or modify a flagged analysis."""

    return await controller.decide(
        response=response,
        review_id=review_id,
        actor=actor,
        decision=body,
        approvals=approvals,
        reviews=reviews,
        orchestrator=orchestrator,
        audit=audit,
    )


@router.post(
    "/{review_id}/escalate",
    response_model=Review,
)
async def escalate_review(
    response: Response,
    body: EscalateRequest = EscalateRequest(),
    review_id: str = REVIEW_ID,
    actor: Actor = Depends(
        require_role(ADMIN),
    ),
    escalations: EscalationService = Depends(
        get_escalation_service,
    ),
    controller: ReviewController = Depends(
        get_review_controller,
    ),
) -> Review:
    """Escalate a pending human review."""

    return await controller.escalate(
        response=response,
        review_id=review_id,
        actor=actor,
        code=body.code,
        escalations=escalations,
    )