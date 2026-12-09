
"""Authorized contract risk report endpoints."""

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Path,
    Query,
    Response,
)

from app.agents.risk.schemas import RiskReport
from app.human_review.report_safety import released_risk
from app.core.roles import ADMIN, USER
from app.core.security import Actor, require_role
from app.dependencies import (
    get_document_service,
    get_orchestrator,
)
from app.orchestration.orchestrator import Orchestrator
from app.services.document_service import (
    DocumentAccessError,
    DocumentService,
)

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
        get_orchestrator
    ),
    documents: DocumentService = Depends(
        get_document_service
    ),
):
    """Return an authorized, released risk assessment."""

    job = await orchestrator.get_authorized_job(
        job_id,
        actor,
    )

    if job is None:
        raise HTTPException(
            status_code=404,
            detail="Job not found",
        )

    if job.workflow != "full_analysis":
        raise HTTPException(
            status_code=404,
            detail="Risk report not available",
        )

    if job.document_id:
        try:
            await documents.get(
                job.document_id,
                actor,
            )
        except DocumentAccessError as exc:
            raise HTTPException(
                status_code=exc.status,
                detail=exc.message,
            ) from None

    released = await orchestrator.get_authorized_result(
        job_id,
        actor,
    )

    if released is None:
        raise HTTPException(
            status_code=404,
            detail="Job not found",
        )

    if released.status != "released":
        raise HTTPException(
            status_code=409,
            detail=(
                released.notice
                or "Risk report is not released yet"
            ),
        )

    if job.result is None or job.result.risk is None:
        raise HTTPException(
            status_code=404,
            detail="Risk report not available",
        )

    report = released_risk(job.result)

    if report is None:
        raise HTTPException(
            status_code=404,
            detail="Report not available",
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

    response.headers["Cache-Control"] = "no-store"

    return report
