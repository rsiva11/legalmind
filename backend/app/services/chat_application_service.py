"""Legal assistant and document Q&A application service."""

from app.core.security import Actor
from app.orchestration.orchestrator import Orchestrator
from app.orchestration.state import WorkflowRequest
from app.schemas.chat import (
    ChatAskRequest,
    ChatAskResponse,
    ChatMode,
    ChatSessionDetail,
    ChatSessionSummary,
)
from app.services.chat_service import (
    ChatAccessError,
    ChatService,
)
from app.services.document_service import DocumentService


class ChatApplicationService:
    """Coordinate authorized legal conversations."""

    def __init__(
        self,
        sessions: ChatService,
    ) -> None:
        self._sessions = sessions

    async def ask(
        self,
        *,
        body: ChatAskRequest,
        actor: Actor,
        orchestrator: Orchestrator,
        documents: DocumentService,
    ) -> ChatAskResponse:
        """Validate a conversation and submit a legal question."""

        question = body.question.strip()

        if not question:
            raise ChatAccessError(
                422,
                "Question must not be empty",
            )

        if body.session_id is not None:
            session = await self._sessions.require_session(
                body.session_id,
                actor,
            )

            if session.get("document_id") != body.document_id:
                raise ChatAccessError(
                    409,
                    (
                        "Conversation document cannot be changed. "
                        "Start a new conversation."
                    ),
                )

        mode: ChatMode = (
            "document_qa"
            if body.document_id
            else "legal_question"
        )

        withheld_count = 0

        if body.document_id is not None:
            record = await documents.require_ready(
                body.document_id,
                actor,
            )

            withheld_count = record.withheld_count

        request = WorkflowRequest(
            question=question,
            document_id=body.document_id,
            mode=mode,
        )

        submission = await orchestrator.submit(
            request,
            document_withheld_count=withheld_count,
            initiator_id=actor.actor_id,
        )

        session_id = await self._sessions.record_turn(
            actor=actor,
            session_id=body.session_id,
            document_id=body.document_id,
            mode=mode,
            job_id=submission.job_id,
            question=question,
        )

        return ChatAskResponse(
            session_id=session_id,
            job_id=submission.job_id,
            mode=mode,
            status="queued",
        )

    async def list_sessions(
        self,
        *,
        actor: Actor,
        limit: int = 50,
    ) -> list[ChatSessionSummary]:
        """Retrieve sessions belonging to the current actor."""

        return await self._sessions.list_sessions(
            actor,
            limit,
        )

    async def get_session(
        self,
        *,
        session_id: str,
        actor: Actor,
        orchestrator: Orchestrator,
    ) -> ChatSessionDetail:
        """Retrieve a private session and authorized results."""

        return await self._sessions.get_session(
            session_id,
            actor,
            orchestrator,
        )

    async def delete_session(
        self,
        *,
        session_id: str,
        actor: Actor,
    ) -> None:
        """Delete a conversation owned by the current actor."""

        await self._sessions.delete_session(
            session_id,
            actor,
        )