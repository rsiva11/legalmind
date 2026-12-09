
"""Document upload, lifecycle and access management."""

import logging
from pathlib import Path

from fastapi import HTTPException, UploadFile

from app.config import get_settings
from app.core.roles import ADMIN
from app.core.security import Actor
from app.knowledge import vector_store
from app.models.contract import DocumentRecord
from app.schemas.contract import (
    ERROR_MESSAGES,
    GENERIC_ERROR,
)
from app.schemas.document import DocumentUploadResponse
from app.services.document_processor import stored_path
from app.utils.file_utils import (
    clean_display_name,
    get_extension,
    safe_stored_name,
    sha256_of,
)
from app.utils.time_utils import utc_now

logger = logging.getLogger(__name__)

PDF_MAGIC = b"%PDF-"
DOCX_MAGIC = b"PK\x03\x04"


async def save_upload(
    file: UploadFile,
) -> DocumentUploadResponse:
    settings = get_settings()

    if not file.filename:
        raise HTTPException(
            status_code=400,
            detail="Missing filename",
        )

    ext = get_extension(file.filename)

    if ext not in settings.allowed_extensions:
        raise HTTPException(
            status_code=415,
            detail=(
                "Unsupported file type. Allowed: "
                f"{settings.allowed_extensions}"
            ),
        )

    max_bytes = settings.max_upload_mb * 1024 * 1024

    data = await file.read(max_bytes + 1)

    if len(data) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=(
                f"File exceeds "
                f"{settings.max_upload_mb} MB limit"
            ),
        )

    if not data:
        raise HTTPException(
            status_code=400,
            detail="File is empty",
        )

    if (
        ext == ".pdf"
        and not data.startswith(PDF_MAGIC)
    ):
        raise HTTPException(
            status_code=400,
            detail="File is not a valid PDF",
        )

    if (
        ext == ".docx"
        and not data.startswith(DOCX_MAGIC)
    ):
        raise HTTPException(
            status_code=400,
            detail="File is not a valid DOCX",
        )

    stored_name = safe_stored_name(file.filename)

    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    (upload_dir / stored_name).write_bytes(data)

    logger.info(
        "Stored upload id=%s size=%d",
        stored_name,
        len(data),
    )

    return DocumentUploadResponse(
        document_id=Path(stored_name).stem,
        original_filename=clean_display_name(
            file.filename
        ),
        extension=ext,
        size_bytes=len(data),
        sha256=sha256_of(data),
        status="uploaded",
    )


class DocumentAccessError(Exception):
    """Safe document access or lifecycle error."""

    def __init__(
        self,
        status: int,
        message: str,
    ) -> None:
        super().__init__(message)

        self.status = status
        self.message = message


def _can_access(
    record: DocumentRecord,
    actor: Actor,
) -> bool:
    return (
        actor.role == ADMIN
        or record.owner_id == actor.actor_id
    )


class DocumentService:
    def __init__(
        self,
        store,
        processor,
        vectors=None,
        *,
        now=utc_now,
    ) -> None:
        self._store = store
        self._processor = processor

        self._vectors = (
            vectors
            if vectors is not None
            else vector_store
        )

        self._now = now

    async def upload(
        self,
        file: UploadFile,
        actor: Actor,
    ) -> DocumentRecord:
        saved = await save_upload(file)
        at = self._now()

        record = DocumentRecord(
            document_id=saved.document_id,
            owner_id=actor.actor_id,
            original_filename=saved.original_filename,
            extension=saved.extension,
            size_bytes=saved.size_bytes,
            sha256=saved.sha256,
            created_at=at,
            updated_at=at,
        )

        try:
            await self._store.create(
                record.model_dump(mode="json")
            )

        except Exception as exc:
            stored_path(
                record.document_id,
                record.extension,
            ).unlink(missing_ok=True)

            logger.error(
                "Could not register upload id=%s: %s",
                record.document_id,
                type(exc).__name__,
            )

            raise

        self._processor.start(record.document_id)

        return record

    async def get(
        self,
        document_id: str,
        actor: Actor,
    ) -> DocumentRecord:
        doc = await self._store.get(document_id)

        record = (
            DocumentRecord.model_validate(doc)
            if doc
            else None
        )

        if (
            record is None
            or not _can_access(record, actor)
        ):
            raise DocumentAccessError(
                404,
                "Document not found",
            )

        return record

    async def list_documents(
        self,
        actor: Actor,
        limit: int = 50,
    ) -> list[DocumentRecord]:
        owner = (
            None
            if actor.role == ADMIN
            else actor.actor_id
        )

        documents = await self._store.list_documents(
            owner,
            limit,
        )

        return [
            DocumentRecord.model_validate(doc)
            for doc in documents
        ]

    async def require_ready(
        self,
        document_id: str,
        actor: Actor,
    ) -> DocumentRecord:
        record = await self.get(
            document_id,
            actor,
        )

        if record.status == "ready":
            return record

        if record.status == "failed":
            reason = ERROR_MESSAGES.get(
                record.error_code or "",
                GENERIC_ERROR,
            )

            raise DocumentAccessError(
                409,
                "This document could not be processed: "
                f"{reason}",
            )

        raise DocumentAccessError(
            409,
            "This document is still being processed",
        )

    async def delete(
        self,
        document_id: str,
        actor: Actor,
    ) -> None:
        record = await self.get(
            document_id,
            actor,
        )

        if record.status in (
            "uploaded",
            "processing",
        ):
            raise DocumentAccessError(
                409,
                "This document is still being processed; "
                "try again when it has finished",
            )

        await self._vectors.delete_document(
            document_id
        )

        stored_path(
            document_id,
            record.extension,
        ).unlink(missing_ok=True)

        await self._store.delete(document_id)
