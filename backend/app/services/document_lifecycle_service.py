"""Application service for document lifecycle operations."""

from typing import Protocol

from fastapi import UploadFile

from app.core.security import Actor
from app.models.contract import DocumentRecord
from app.services.audit_service import AuditService
from app.services.document_service import DocumentService


class DocumentReviewCleanup(Protocol):
    """Required interface for document review cleanup."""

    async def delete_for_document(
        self,
        document_id: str,
    ) -> None:
        ...


class DocumentLifecycleService:
    """Coordinate document lifecycle business operations."""

    def __init__(
        self,
        documents: DocumentService,
        *,
        audit: AuditService | None = None,
        reviews: DocumentReviewCleanup | None = None,
    ) -> None:
        self._documents = documents
        self._audit = audit
        self._reviews = reviews

    async def upload(
        self,
        *,
        file: UploadFile,
        actor: Actor,
    ) -> DocumentRecord:
        """Upload a document and record its audit event."""

        record = await self._documents.upload(
            file,
            actor,
        )

        if self._audit is not None:
            await self._audit.log_event(
                actor=actor,
                action="document_uploaded",
                resource_type="document",
                resource_id=record.document_id,
                metadata={
                    "extension": record.extension,
                    "size_bytes": record.size_bytes,
                },
            )

        return record

    async def list_documents(
        self,
        *,
        actor: Actor,
        limit: int = 50,
    ) -> list[DocumentRecord]:
        """Retrieve documents visible to the current actor."""

        return await self._documents.list_documents(
            actor,
            limit,
        )

    async def get_document(
        self,
        *,
        document_id: str,
        actor: Actor,
    ) -> DocumentRecord:
        """Retrieve an authorized document."""

        return await self._documents.get(
            document_id,
            actor,
        )

    async def delete_document(
        self,
        *,
        document_id: str,
        actor: Actor,
    ) -> None:
        """Delete an authorized document and its reviews."""

        await self._documents.delete(
            document_id,
            actor,
        )

        if self._reviews is not None:
            await self._reviews.delete_for_document(
                document_id,
            )