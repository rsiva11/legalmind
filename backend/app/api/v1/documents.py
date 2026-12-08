from fastapi import APIRouter, Depends, File, HTTPException, Path, Query, Request, Response, UploadFile

from app.core.security import Actor, require_role
from app.dependencies import get_document_service
from app.schemas.contract import DocumentView
from app.services.document_service import DocumentAccessError, DocumentService

from app.dependencies import get_audit_service, get_document_service
from app.services.audit_service import AuditService

router = APIRouter()

DOCUMENT_ID = Path(..., pattern=r"^[a-f0-9]{32}$", description="The document id returned by the upload")


def _refuse(exc: DocumentAccessError) -> HTTPException:
    return HTTPException(status_code=exc.status, detail=exc.message)


@router.post("/upload", response_model=DocumentView, status_code=202)
async def upload_document(
    file: UploadFile = File(...),
    actor: Actor = Depends(require_role("user", "reviewer")),
    service: DocumentService = Depends(get_document_service),
    audit: AuditService | None = Depends(get_audit_service),
):
    """Upload a contract (.pdf, .docx or .txt). It is checked and stored now, then processed in the
    background: poll GET /documents/{document_id} until its status is 'ready'."""
    record = await service.upload(file, actor)
    if audit is not None:
        await audit.log_event(
            actor=actor,
            action="document_uploaded",
            resource_type="document",
            resource_id=record.document_id,
            metadata={"extension": record.extension, "size_bytes": record.size_bytes},
        )
    return DocumentView.from_record(record)

@router.get("", response_model=list[DocumentView])
async def list_documents(
    limit: int = Query(50, ge=1, le=200),
    actor: Actor = Depends(require_role("user", "reviewer")),
    service: DocumentService = Depends(get_document_service),
):
    """Your documents, newest first. Reviewers see all documents."""
    return [DocumentView.from_record(r) for r in await service.list_documents(actor, limit)]


@router.get("/{document_id}", response_model=DocumentView)
async def get_document(
    document_id: str = DOCUMENT_ID,
    actor: Actor = Depends(require_role("user", "reviewer")),
    service: DocumentService = Depends(get_document_service),
):
    try:
        return DocumentView.from_record(await service.get(document_id, actor))
    except DocumentAccessError as exc:
        raise _refuse(exc) from None


@router.delete("/{document_id}", status_code=204, response_class=Response)
async def delete_document(
    request: Request,
    document_id: str = DOCUMENT_ID,
    actor: Actor = Depends(require_role("user", "reviewer")),
    service: DocumentService = Depends(get_document_service),
):
    """Delete the file, its stored text chunks, the record, and its reviews."""
    try:
        await service.delete(document_id, actor)
    except DocumentAccessError as exc:
        raise _refuse(exc) from None

    reviews = getattr(request.app.state, "reviews", None)
    if reviews is not None:
        await reviews.delete_for_document(document_id)
    return Response(status_code=204)