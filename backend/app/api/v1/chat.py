"""Legal assistant and document Q&A API routes."""

from fastapi import (
    APIRouter,
    Depends,
    Path,
    Query,
    Response,
    status,
)

from app.controllers.chat_controller import ChatController
from app.core.roles import ADMIN, USER
from app.core.security import Actor, require_role
from app.dependencies import (
    get_document_service,
    get_orchestrator,
)
from app.orchestration.orchestrator import Orchestrator
from app.schemas.chat import (
    ChatAskRequest,
    ChatAskResponse,
    ChatSessionDetail,
    ChatSessionSummary,
)
from app.services.chat_application_service import (
    ChatApplicationService,
)
from app.services.chat_service import ChatService
from app.services.document_service import DocumentService


router = APIRouter()

_chat_service = ChatService()


def get_chat_controller() -> ChatController:
    """Construct the chat application controller."""

    return ChatController(
        ChatApplicationService(_chat_service),
    )


SESSION_ID = Path(
    ...,
    pattern=r"^[a-f0-9]{32}$",
    description="The chat session ID",
)


@router.post(
    "/ask",
    response_model=ChatAskResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def ask_chat(
    body: ChatAskRequest,
    response: Response,
    actor: Actor = Depends(require_role(USER, ADMIN)),
    orchestrator: Orchestrator = Depends(
        get_orchestrator,
    ),
    documents: DocumentService = Depends(
        get_document_service,
    ),
    controller: ChatController = Depends(
        get_chat_controller,
    ),
) -> ChatAskResponse:
    """Submit an authorized legal or document question."""

    return await controller.ask(
        body=body,
        response=response,
        actor=actor,
        orchestrator=orchestrator,
        documents=documents,
    )


@router.get(
    "/sessions",
    response_model=list[ChatSessionSummary],
)
async def list_chat_sessions(
    response: Response,
    limit: int = Query(50, ge=1, le=200),
    actor: Actor = Depends(require_role(USER, ADMIN)),
    controller: ChatController = Depends(
        get_chat_controller,
    ),
) -> list[ChatSessionSummary]:
    """List sessions owned by the authenticated actor."""

    return await controller.list_sessions(
        response=response,
        actor=actor,
        limit=limit,
    )


@router.get(
    "/sessions/{session_id}",
    response_model=ChatSessionDetail,
)
async def get_chat_session(
    response: Response,
    session_id: str = SESSION_ID,
    actor: Actor = Depends(require_role(USER, ADMIN)),
    orchestrator: Orchestrator = Depends(
        get_orchestrator,
    ),
    controller: ChatController = Depends(
        get_chat_controller,
    ),
) -> ChatSessionDetail:
    """Retrieve an authorized conversation."""

    return await controller.get_session(
        response=response,
        session_id=session_id,
        actor=actor,
        orchestrator=orchestrator,
    )


@router.delete(
    "/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_chat_session(
    session_id: str = SESSION_ID,
    actor: Actor = Depends(require_role(USER, ADMIN)),
    controller: ChatController = Depends(
        get_chat_controller,
    ),
) -> Response:
    """Delete a conversation owned by the current actor."""

    return await controller.delete_session(
        session_id=session_id,
        actor=actor,
    )