"""Legal assistant request and response controller."""

from fastapi import HTTPException, Response, status

from app.core.security import Actor
from app.guardrails.result import GuardrailBlocked
from app.orchestration.orchestrator import Orchestrator
from app.orchestration.router import RoutingError
from app.schemas.chat import (
    ChatAskRequest,
    ChatAskResponse,
    ChatSessionDetail,
    ChatSessionSummary,
)
from app.services.chat_application_service import (
    ChatApplicationService,
)
from app.services.chat_service import ChatAccessError
from app.services.document_service import (
    DocumentAccessError,
    DocumentService,
)


class ChatController:
    """Coordinate secure chat API responses."""

    def __init__(
        self,
        service: ChatApplicationService,
    ) -> None:
        self._service = service

    @staticmethod
    def _access_error(
        exc: ChatAccessError | DocumentAccessError,
    ) -> HTTPException:
        return HTTPException(
            status_code=exc.status,
            detail=exc.message,
            headers={"Cache-Control": "no-store"},
        )

    async def ask(
        self,
        *,
        body: ChatAskRequest,
        response: Response,
        actor: Actor,
        orchestrator: Orchestrator,
        documents: DocumentService,
    ) -> ChatAskResponse:
        """Submit a guarded legal assistant request."""

        response.headers["Cache-Control"] = "no-store"

        try:
            return await self._service.ask(
                body=body,
                actor=actor,
                orchestrator=orchestrator,
                documents=documents,
            )

        except (
            ChatAccessError,
            DocumentAccessError,
        ) as exc:
            raise self._access_error(exc) from None

        except GuardrailBlocked as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=exc.message,
                headers={"Cache-Control": "no-store"},
            ) from None

        except RoutingError as exc:
            raise HTTPException(
                status_code=422,
                detail=str(exc),
                headers={"Cache-Control": "no-store"},
            ) from None

    async def list_sessions(
        self,
        *,
        response: Response,
        actor: Actor,
        limit: int,
    ) -> list[ChatSessionSummary]:
        """Return private conversation summaries."""

        response.headers["Cache-Control"] = "no-store"

        try:
            return await self._service.list_sessions(
                actor=actor,
                limit=limit,
            )

        except ChatAccessError as exc:
            raise self._access_error(exc) from None

    async def get_session(
        self,
        *,
        response: Response,
        session_id: str,
        actor: Actor,
        orchestrator: Orchestrator,
    ) -> ChatSessionDetail:
        """Return a private conversation and its results."""

        response.headers["Cache-Control"] = "no-store"

        try:
            return await self._service.get_session(
                session_id=session_id,
                actor=actor,
                orchestrator=orchestrator,
            )

        except ChatAccessError as exc:
            raise self._access_error(exc) from None

    async def delete_session(
        self,
        *,
        session_id: str,
        actor: Actor,
    ) -> Response:
        """Delete an authorized conversation."""

        try:
            await self._service.delete_session(
                session_id=session_id,
                actor=actor,
            )

        except ChatAccessError as exc:
            raise self._access_error(exc) from None

        return Response(
            status_code=status.HTTP_204_NO_CONTENT,
            headers={"Cache-Control": "no-store"},
        )