
"""Authorized contract report retrieval and export."""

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
from app.human_review.release import ReleasedResult
from app.orchestration.orchestrator import Orchestrator
from app.services.document_service import (
    DocumentAccessError,
    DocumentService,
)
from app.services.report_service import (
    ReportNotReadyError,
    ReportService,
)

router = APIRouter()
_reports = ReportService()

JOB_ID = Path(
    ...,
    pattern=r"^[a-f0-9]{32}$",
    description="The full_analysis job ID",
)


async def _load_bundle(
    job_id: str,
    actor: Actor,
    orchestrator: Orchestrator,
    documents: DocumentService,
):
    """Authorize access before loading report content."""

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
            detail="Contract report not available",
        )

    doc_name = None

    if job.document_id:
        try:
            document = await documents.get(
                job.document_id,
                actor,
            )
            doc_name = document.original_filename

        except DocumentAccessError as exc:
            raise HTTPException(
                status_code=exc.status,
                detail=exc.message,
            ) from None

    released = await orchestrator.get_authorized_result(
        job_id,
        actor,
    )

    try:
        checked = _reports.ensure_released(released)

    except ReportNotReadyError as exc:
        raise HTTPException(
            status_code=exc.status,
            detail=exc.message,
        ) from None

    compliance = (
        job.result.compliance
        if job.result
        else None
    )

    risks = (
        job.result.risk
        if job.result
        else None
    )

    return checked, doc_name, compliance, risks


@router.get(
    "/{job_id}",
    response_model=ReleasedResult,
)
async def get_report_json(
    response: Response,
    job_id: str = JOB_ID,
    actor: Actor = Depends(require_role(USER, ADMIN)),
    orchestrator: Orchestrator = Depends(
        get_orchestrator
    ),
    documents: DocumentService = Depends(
        get_document_service
    ),
):
    """Return the released contract report as JSON."""

    checked, _, _, _ = await _load_bundle(
        job_id,
        actor,
        orchestrator,
        documents,
    )

    response.headers["Cache-Control"] = "no-store"

    return checked


@router.get("/{job_id}/markdown")
async def download_report_markdown(
    job_id: str = JOB_ID,
    actor: Actor = Depends(require_role(USER, ADMIN)),
    orchestrator: Orchestrator = Depends(
        get_orchestrator
    ),
    documents: DocumentService = Depends(
        get_document_service
    ),
):
    """Download the released report as Markdown."""

    checked, _, compliance, risks = await _load_bundle(
        job_id,
        actor,
        orchestrator,
        documents,
    )

    markdown = _reports.to_markdown(
        checked,
        compliance=compliance,
        risks=risks,
    )

    return Response(
        content=markdown,
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": (
                f'attachment; filename="'
                f'legalmind-report-{job_id}.md"'
            ),
            "Cache-Control": "no-store",
        },
    )


@router.get("/{job_id}/pdf")
async def download_report_pdf(
    job_id: str = JOB_ID,
    actor: Actor = Depends(require_role(USER, ADMIN)),
    orchestrator: Orchestrator = Depends(
        get_orchestrator
    ),
    documents: DocumentService = Depends(
        get_document_service
    ),
):
    """Download the released contract report as PDF."""

    checked, doc_name, compliance, risks = (
        await _load_bundle(
            job_id,
            actor,
            orchestrator,
            documents,
        )
    )

    pdf_bytes = _reports.to_pdf(
        checked,
        document_name=doc_name,
        compliance=compliance,
        risks=risks,
    )

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": (
                f'attachment; filename="'
                f'legalmind-report-{job_id}.pdf"'
            ),
            "Cache-Control": "no-store",
        },
    )
