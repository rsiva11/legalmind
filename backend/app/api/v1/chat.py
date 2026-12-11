
"""Legal assistant and document Q&A endpoints."""

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Path,
    Query,
    Response,
)

from app.core.roles import ADMIN, USER
from app.core.security import Actor, require_role
from app.dependencies import (
    get_document_service,
    get_orchestrator,
)
from app.guardrails.result import GuardrailBlocked
from app.orchestration.orchestrator import Orchestrator
from app.orchestration.router import RoutingError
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
from app.services.document_service import (
    DocumentAccessError,
    DocumentService,
)

router = APIRouter()
_chat_service = ChatService()

SESSION_ID = Path(
    ...,
    pattern=r"^[a-f0-9]{32}$",
    description="The chat session ID",
)


@router.post(
    "/ask",
    response_model=ChatAskResponse,
    status_code=202,
)
async def ask_chat(
    body: ChatAskRequest,
    response: Response,
    actor: Actor = Depends(require_role(USER, ADMIN)),
    orchestrator: Orchestrator = Depends(
        get_orchestrator
    ),
    documents: DocumentService = Depends(
        get_document_service
    ),
):
    """Submit an authorized legal or document question."""

    response.headers["Cache-Control"] = "no-store"

    question = body.question.strip()

    if not question:
        raise HTTPException(
            status_code=422,
            detail="Question must not be empty",
        )

    # Authorize an existing conversation before
    # creating any background orchestration job.
    if body.session_id is not None:
        try:
            session = await _chat_service.require_session(
                body.session_id,
                actor,
            )

        except ChatAccessError as exc:
            raise HTTPException(
                status_code=exc.status,
                detail=exc.message,
            ) from None

        if session.get("document_id") != body.document_id:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Conversation document cannot be changed. "
                    "Start a new conversation."
                ),
            )

    mode: ChatMode = (
        "document_qa"
        if body.document_id
        else "legal_question"
    )

    withheld = 0

    if body.document_id is not None:
        try:
            record = await documents.require_ready(
                body.document_id,
                actor,
            )

        except DocumentAccessError as exc:
            raise HTTPException(
                status_code=exc.status,
                detail=exc.message,
            ) from None

        withheld = record.withheld_count

    request = WorkflowRequest(
        question=question,
        document_id=body.document_id,
        mode=mode,
    )

    try:
        submission = await orchestrator.submit(
            request,
            document_withheld_count=withheld,
            initiator_id=actor.actor_id,
        )

    except GuardrailBlocked as exc:
        raise HTTPException(
            status_code=400,
            detail=exc.message,
        ) from None

    except RoutingError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from None

    try:
        session_id = await _chat_service.record_turn(
            actor=actor,
            session_id=body.session_id,
            document_id=body.document_id,
            mode=mode,
            job_id=submission.job_id,
            question=question,
        )

    except ChatAccessError as exc:
        raise HTTPException(
            status_code=exc.status,
            detail=exc.message,
        ) from None

    return ChatAskResponse(
        session_id=session_id,
        job_id=submission.job_id,
        mode=mode,
        status="queued",
    )


@router.get(
    "/sessions",
    response_model=list[ChatSessionSummary],
)
async def list_chat_sessions(
    response: Response,
    limit: int = Query(
        50,
        ge=1,
        le=200,
    ),
    actor: Actor = Depends(require_role(USER, ADMIN)),
):
    """List private sessions for the authenticated owner."""

    response.headers["Cache-Control"] = "no-store"

    return await _chat_service.list_sessions(
        actor,
        limit,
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
        get_orchestrator
    ),
):
    """Retrieve an authorized session and released results."""

    response.headers["Cache-Control"] = "no-store"

    try:
        return await _chat_service.get_session(
            session_id,
            actor,
            orchestrator,
        )

    except ChatAccessError as exc:
        raise HTTPException(
            status_code=exc.status,
            detail=exc.message,
        ) from None


@router.delete(
    "/sessions/{session_id}",
    status_code=204,
    response_class=Response,
)
async def delete_chat_session(
    session_id: str = SESSION_ID,
    actor: Actor = Depends(require_role(USER, ADMIN)),
):
    """Delete a conversation owned by the authenticated actor."""

    try:
        await _chat_service.delete_session(
            session_id,
            actor,
        )

    except ChatAccessError as exc:
        raise HTTPException(
            status_code=exc.status,
            detail=exc.message,
        ) from None

    return Response(
        status_code=204,
        headers={"Cache-Control": "no-store"},
    )
