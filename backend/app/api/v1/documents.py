
"""Authorized document lifecycle endpoints."""

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Path,
    Query,
    Request,
    Response,
    UploadFile,
)

from app.core.roles import ADMIN, USER
from app.core.security import Actor, require_role
from app.dependencies import (
    get_audit_service,
    get_document_service,
)
from app.schemas.contract import DocumentView
from app.services.audit_service import AuditService
from app.services.document_service import (
    DocumentAccessError,
    DocumentService,
)

router = APIRouter()

DOCUMENT_ID = Path(
    ...,
    pattern=r"^[a-f0-9]{32}$",
    description="The document ID returned by the upload",
)


def _refuse(
    exc: DocumentAccessError,
) -> HTTPException:
    return HTTPException(
        status_code=exc.status,
        detail=exc.message,
    )


@router.post(
    "/upload",
    response_model=DocumentView,
    status_code=202,
)
async def upload_document(
    file: UploadFile = File(...),
    actor: Actor = Depends(require_role(USER, ADMIN)),
    service: DocumentService = Depends(
        get_document_service
    ),
    audit: AuditService | None = Depends(
        get_audit_service
    ),
):
    """Upload and process a contract asynchronously."""

    record = await service.upload(
        file,
        actor,
    )

    if audit is not None:
        await audit.log_event(
            actor=actor,
            action="document_uploaded",
            resource_type="document",
            resource_id=record.document_id,
            metadata={
                "extension": record.extension,
                "size_bytes": record.size_bytes,
            },
        )

    return DocumentView.from_record(record)


@router.get(
    "",
    response_model=list[DocumentView],
)
async def list_documents(
    limit: int = Query(50, ge=1, le=200),
    actor: Actor = Depends(require_role(USER, ADMIN)),
    service: DocumentService = Depends(
        get_document_service
    ),
):
    """Users see their documents; admins see all documents."""

    records = await service.list_documents(
        actor,
        limit,
    )

    return [
        DocumentView.from_record(record)
        for record in records
    ]


@router.get(
    "/{document_id}",
    response_model=DocumentView,
)
async def get_document(
    document_id: str = DOCUMENT_ID,
    actor: Actor = Depends(require_role(USER, ADMIN)),
    service: DocumentService = Depends(
        get_document_service
    ),
):
    """Retrieve an authorized document."""

    try:
        record = await service.get(
            document_id,
            actor,
        )

        return DocumentView.from_record(record)

    except DocumentAccessError as exc:
        raise _refuse(exc) from None


@router.delete(
    "/{document_id}",
    status_code=204,
    response_class=Response,
)
async def delete_document(
    request: Request,
    document_id: str = DOCUMENT_ID,
    actor: Actor = Depends(require_role(USER, ADMIN)),
    service: DocumentService = Depends(
        get_document_service
    ),
):
    """Delete an authorized document and its reviews."""

    try:
        await service.delete(
            document_id,
            actor,
        )

    except DocumentAccessError as exc:
        raise _refuse(exc) from None

    reviews = getattr(
        request.app.state,
        "reviews",
        None,
    )

    if reviews is not None:
        await reviews.delete_for_document(
            document_id
        )

    return Response(status_code=204)
