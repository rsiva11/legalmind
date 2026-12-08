from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.human_review.release import ReleasedResult

from pydantic import BaseModel, ConfigDict, Field

ChatMode = Literal["document_qa", "legal_question"]


class ChatAskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    document_id: str | None = Field(None, pattern=r"^[a-f0-9]{32}$")
    session_id: str | None = Field(None, pattern=r"^[a-f0-9]{32}$")


class ChatTurn(BaseModel):
    job_id: str
    mode: ChatMode
    question: str
    created_at: datetime
    result: ReleasedResult | None = None


class ChatAskResponse(BaseModel):
    session_id: str
    job_id: str
    mode: ChatMode
    status: str


class ChatSessionSummary(BaseModel):
    session_id: str
    document_id: str | None = None
    title: str
    turn_count: int
    created_at: datetime
    updated_at: datetime


class ChatSessionDetail(BaseModel):
    session_id: str
    document_id: str | None = None
    title: str
    turns: list[ChatTurn] = []
    created_at: datetime
    updated_at: datetime

class ChatAskRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"question": "What is an arbitration agreement?"}]
        }
    )
    question: str = Field(min_length=1, max_length=2000)
    document_id: str | None = Field(None, pattern=r"^[a-f0-9]{32}$")
    session_id: str | None = Field(None, pattern=r"^[a-f0-9]{32}$")