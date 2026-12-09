
"""Owner-authorized chat session persistence."""

from __future__ import annotations

import uuid

from app.config import get_settings
from app.core.security import Actor
from app.database.mongodb import get_database
from app.schemas.chat import (
    ChatMode,
    ChatSessionDetail,
    ChatSessionSummary,
    ChatTurn,
)
from app.utils.time_utils import utc_now


def _col():
    collection_name = getattr(
        get_settings(),
        "chats_collection",
        "chats",
    )

    return get_database()[collection_name]


class ChatAccessError(Exception):
    """Safe chat session access error."""

    def __init__(
        self,
        status: int,
        message: str,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class ChatService:
    @staticmethod
    def _owner_filter(
        session_id: str,
        actor: Actor,
    ) -> dict:
        """Scope session operations to the authenticated owner."""

        return {
            "_id": session_id,
            "owner_id": actor.actor_id,
        }

    async def require_session(
        self,
        session_id: str,
        actor: Actor,
    ) -> dict:
        """Retrieve a session only when owned by the actor."""

        document = await _col().find_one(
            self._owner_filter(
                session_id,
                actor,
            )
        )

        if document is None:
            raise ChatAccessError(
                404,
                "Chat session not found",
            )

        return document

    async def record_turn(
        self,
        *,
        actor: Actor,
        session_id: str | None,
        document_id: str | None,
        mode: ChatMode,
        job_id: str,
        question: str,
    ) -> str:
        """Create a session or append an authorized turn."""

        now = utc_now()

        sid = (
            session_id
            or uuid.uuid4().hex
        )

        turn = ChatTurn(
            job_id=job_id,
            mode=mode,
            question=question.strip(),
            created_at=now,
        ).model_dump(mode="json")

        if session_id:
            result = await _col().update_one(
                self._owner_filter(
                    sid,
                    actor,
                ),
                {
                    "$push": {
                        "turns": turn,
                    },
                    "$set": {
                        "updated_at": now.isoformat(),
                    },
                },
            )

            if result.matched_count == 0:
                raise ChatAccessError(
                    404,
                    "Chat session not found",
                )

            return sid

        await _col().insert_one(
            {
                "_id": sid,
                "owner_id": actor.actor_id,
                "document_id": document_id,
                "title": question.strip()[:80],
                "turns": [turn],
                "created_at": now.isoformat(),
                "updated_at": now.isoformat(),
            }
        )

        return sid

    async def list_sessions(
        self,
        actor: Actor,
        limit: int = 50,
    ) -> list[ChatSessionSummary]:
        """List sessions belonging to the authenticated actor."""

        cursor = (
            _col()
            .find({
                "owner_id": actor.actor_id,
            })
            .sort("updated_at", -1)
            .limit(limit)
        )

        sessions: list[ChatSessionSummary] = []

        async for document in cursor:
            sessions.append(
                ChatSessionSummary(
                    session_id=document["_id"],
                    document_id=document.get(
                        "document_id"
                    ),
                    title=document.get(
                        "title",
                        "Chat",
                    ),
                    turn_count=len(
                        document.get("turns", [])
                    ),
                    created_at=document["created_at"],
                    updated_at=document["updated_at"],
                )
            )

        return sessions

    async def get_session(
        self,
        session_id: str,
        actor: Actor,
        orchestrator,
    ) -> ChatSessionDetail:
        """Retrieve a private session with authorized results."""

        document = await self.require_session(
            session_id,
            actor,
        )

        turns: list[ChatTurn] = []

        for raw in document.get("turns", []):
            turn = ChatTurn.model_validate(raw)

            turn.result = (
                await orchestrator.get_authorized_result(
                    turn.job_id,
                    actor,
                )
            )

            turns.append(turn)

        return ChatSessionDetail(
            session_id=document["_id"],
            document_id=document.get("document_id"),
            title=document.get("title", "Chat"),
            turns=turns,
            created_at=document["created_at"],
            updated_at=document["updated_at"],
        )

    async def delete_session(
        self,
        session_id: str,
        actor: Actor,
    ) -> None:
        """Delete a session only when owned by the actor."""

        result = await _col().delete_one(
            self._owner_filter(
                session_id,
                actor,
            )
        )

        if result.deleted_count == 0:
            raise ChatAccessError(
                404,
                "Chat session not found",
            )
