"""Chat session persistence backed by MongoDB and existing Orchestrator jobs."""

from __future__ import annotations

import uuid

from app.config import get_settings
from app.core.security import Actor
from app.database.mongodb import get_database
from app.schemas.chat import ChatMode, ChatSessionDetail, ChatSessionSummary, ChatTurn
from app.utils.time_utils import utc_now


def _col():
    col_name = getattr(get_settings(), "chats_collection", "chats")
    return get_database()[col_name]


class ChatAccessError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class ChatService:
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
        """Create a session if needed and append a chat turn."""
        now = utc_now()
        sid = session_id or uuid.uuid4().hex
        turn = ChatTurn(
            job_id=job_id,
            mode=mode,
            question=question.strip(),
            created_at=now,
        ).model_dump(mode="json")

        if session_id:
            existing = await _col().find_one({"_id": sid, "owner_id": actor.actor_id})
            if existing is None:
                raise ChatAccessError(404, "Chat session not found")
            await _col().update_one(
                {"_id": sid},
                {"$push": {"turns": turn}, "$set": {"updated_at": now.isoformat()}},
            )
            return sid

        title = question.strip()[:80]
        await _col().insert_one(
            {
                "_id": sid,
                "owner_id": actor.actor_id,
                "document_id": document_id,
                "title": title,
                "turns": [turn],
                "created_at": now.isoformat(),
                "updated_at": now.isoformat(),
            }
        )
        return sid

    async def list_sessions(self, actor: Actor, limit: int = 50) -> list[ChatSessionSummary]:
        cursor = _col().find({"owner_id": actor.actor_id}).sort("updated_at", -1).limit(limit)
        out: list[ChatSessionSummary] = []
        async for doc in cursor:
            out.append(
                ChatSessionSummary(
                    session_id=doc["_id"],
                    document_id=doc.get("document_id"),
                    title=doc.get("title", "Chat"),
                    turn_count=len(doc.get("turns", [])),
                    created_at=doc["created_at"],
                    updated_at=doc["updated_at"],
                )
            )
        return out

    async def get_session(
        self,
        session_id: str,
        actor: Actor,
        orchestrator,
    ) -> ChatSessionDetail:
        doc = await _col().find_one({"_id": session_id})
        if doc is None or (doc.get("owner_id") != actor.actor_id and actor.role not in ("reviewer", "senior")):
            raise ChatAccessError(404, "Chat session not found")

        turns: list[ChatTurn] = []
        for raw in doc.get("turns", []):
            turn = ChatTurn.model_validate(raw)
            turn.result = await orchestrator.get_result(turn.job_id)
            turns.append(turn)

        return ChatSessionDetail(
            session_id=doc["_id"],
            document_id=doc.get("document_id"),
            title=doc.get("title", "Chat"),
            turns=turns,
            created_at=doc["created_at"],
            updated_at=doc["updated_at"],
        )

    async def delete_session(self, session_id: str, actor: Actor) -> None:
        doc = await _col().find_one({"_id": session_id})
        if doc is None or (doc.get("owner_id") != actor.actor_id and actor.role not in ("reviewer", "senior")):
            raise ChatAccessError(404, "Chat session not found")
        await _col().delete_one({"_id": session_id})