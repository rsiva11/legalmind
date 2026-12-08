from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response

from app.agents.risk.schemas import RiskReport
from app.core.security import Actor, require_role
from app.dependencies import get_document_service, get_orchestrator
from app.orchestration.orchestrator import Orchestrator
from app.services.document_service import DocumentAccessError, DocumentService

router = APIRouter()

JOB_ID = Path(..., pattern=r"^[a-f0-9]{32}$", description="The full_analysis job id")


@router.get("/{job_id}", response_model=RiskReport)
async def get_risk_report(
    response: Response,
    job_id: str = JOB_ID,
    category: str | None = Query(None, description="Optional risk category filter"),
    actor: Actor = Depends(require_role("user", "reviewer", "senior")),
    orchestrator: Orchestrator = Depends(get_orchestrator),
    documents: DocumentService = Depends(get_document_service),
):
    """Return risk findings and score for a completed full_analysis job (respects human-review gating)."""
    released = await orchestrator.get_result(job_id)
    if released is None:
        raise HTTPException(status_code=404, detail="Job not found")

    if released.status != "released" and actor.role == "user":
        raise HTTPException(status_code=409, detail=released.notice or "Risk report is not released yet")

    job = await orchestrator.get_job(job_id)
    if job is None or job.result is None or job.result.risk is None:
        raise HTTPException(status_code=404, detail="Risk report not available for this job")

    if job.document_id:
        try:
            await documents.get(job.document_id, actor)
        except DocumentAccessError as exc:
            raise HTTPException(status_code=exc.status, detail=exc.message) from None

    report = job.result.risk
    if category:
        filtered = [f for f in report.findings if f.category == category]
        report = report.model_copy(update={"findings": filtered})

    response.headers["Cache-Control"] = "no-store"
    return report