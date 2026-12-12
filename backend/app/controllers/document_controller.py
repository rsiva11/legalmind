"""Document lifecycle request and response controller."""

from fastapi import (
    HTTPException,
    Response,
    UploadFile,
    status,
)

from app.core.security import Actor
from app.schemas.contract import DocumentView
from app.services.document_lifecycle_service import (
    DocumentLifecycleService,
)
from app.services.document_service import (
    DocumentAccessError,
)


class DocumentController:
    """Translate document operations into API responses."""

    def __init__(
        self,
        service: DocumentLifecycleService,
    ) -> None:
        self._service = service

    @staticmethod
    def _translate_error(
        exc: DocumentAccessError,
    ) -> HTTPException:
        return HTTPException(
            status_code=exc.status,
            detail=exc.message,
        )

    async def upload_document(
        self,
        *,
        file: UploadFile,
        actor: Actor,
    ) -> DocumentView:
        """Upload and queue a document for processing."""

        try:
            record = await self._service.upload(
                file=file,
                actor=actor,
            )

        except DocumentAccessError as exc:
            raise self._translate_error(exc) from None

        return DocumentView.from_record(record)

    async def list_documents(
        self,
        *,
        actor: Actor,
        limit: int,
    ) -> list[DocumentView]:
        """Return authorized document representations."""

        try:
            records = await self._service.list_documents(
                actor=actor,
                limit=limit,
            )

        except DocumentAccessError as exc:
            raise self._translate_error(exc) from None

        return [
            DocumentView.from_record(record)
            for record in records
        ]

    async def get_document(
        self,
        *,
        document_id: str,
        actor: Actor,
    ) -> DocumentView:
        """Retrieve a document without exposing internal data."""

        try:
            record = await self._service.get_document(
                document_id=document_id,
                actor=actor,
            )

        except DocumentAccessError as exc:
            raise self._translate_error(exc) from None

        return DocumentView.from_record(record)

    async def delete_document(
        self,
        *,
        document_id: str,
        actor: Actor,
    ) -> Response:
        """Delete a document and return an empty response."""

        try:
            await self._service.delete_document(
                document_id=document_id,
                actor=actor,
            )

        except DocumentAccessError as exc:
            raise self._translate_error(exc) from None

        return Response(
            status_code=status.HTTP_204_NO_CONTENT,
        )