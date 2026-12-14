"""Authorized document lifecycle API routes."""

from fastapi import (
    APIRouter,
    Depends,
    File,
    Path,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)

from app.controllers.document_controller import (
    DocumentController,
)
from app.core.roles import ADMIN, USER
from app.core.security import Actor, require_role
from app.dependencies import (
    get_audit_service,
    get_document_service,
)
from app.schemas.contract import DocumentView
from app.services.audit_service import AuditService
from app.services.document_lifecycle_service import (
    DocumentLifecycleService,
)
from app.services.document_service import DocumentService


router = APIRouter()

DOCUMENT_ID = Path(
    ...,
    pattern=r"^[a-f0-9]{32}$",
    description="The document ID returned by the upload",
)


@router.post(
    "/upload",
    response_model=DocumentView,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_document(
    file: UploadFile = File(...),
    actor: Actor = Depends(require_role(USER, ADMIN)),
    service: DocumentService = Depends(
        get_document_service,
    ),
    audit: AuditService | None = Depends(
        get_audit_service,
    ),
) -> DocumentView:
    """Upload and process a contract asynchronously."""

    lifecycle = DocumentLifecycleService(
        documents=service,
        audit=audit,
    )

    return await DocumentController(
        lifecycle,
    ).upload_document(
        file=file,
        actor=actor,
    )


@router.get(
    "",
    response_model=list[DocumentView],
)
async def list_documents(
    limit: int = Query(50, ge=1, le=200),
    actor: Actor = Depends(require_role(USER, ADMIN)),
    service: DocumentService = Depends(
        get_document_service,
    ),
) -> list[DocumentView]:
    """List only the authenticated account's documents, regardless of role."""

    lifecycle = DocumentLifecycleService(
        documents=service,
    )

    return await DocumentController(
        lifecycle,
    ).list_documents(
        actor=actor,
        limit=limit,
    )


@router.get(
    "/{document_id}",
    response_model=DocumentView,
)
async def get_document(
    document_id: str = DOCUMENT_ID,
    actor: Actor = Depends(require_role(USER, ADMIN)),
    service: DocumentService = Depends(
        get_document_service,
    ),
) -> DocumentView:
    """Retrieve an authorized document."""

    lifecycle = DocumentLifecycleService(
        documents=service,
    )

    return await DocumentController(
        lifecycle,
    ).get_document(
        document_id=document_id,
        actor=actor,
    )


@router.delete(
    "/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_document(
    request: Request,
    document_id: str = DOCUMENT_ID,
    actor: Actor = Depends(require_role(USER, ADMIN)),
    service: DocumentService = Depends(
        get_document_service,
    ),
) -> Response:
    """Delete an authorized document and its reviews."""

    lifecycle = DocumentLifecycleService(
        documents=service,
        reviews=getattr(
            request.app.state,
            "reviews",
            None,
        ),
    )

    return await DocumentController(
        lifecycle,
    ).delete_document(
        document_id=document_id,
        actor=actor,
    )