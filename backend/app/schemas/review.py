from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ReviewStatus = Literal["pending", "approved", "rejected", "modified"]
Priority = Literal["normal", "high"]
Level = Literal["reviewer", "senior"]
EventAction = Literal["opened", "approved", "rejected", "modified", "escalated"]


class ReviewEvent(BaseModel):
    at: datetime
    actor: str = Field(max_length=100)
    action: EventAction
    code: str | None = Field(None, max_length=60)  # a fixed code, never free text


class Review(BaseModel):
    review_id: str  # equal to the job id: one review per job
    job_id: str
    workflow: str
    document_id: str | None = None
    status: ReviewStatus = "pending"
    priority: Priority = "normal"
    level: Level = "reviewer"
    codes: list[str] = []
    reasons: list[str] = []  # fixed sentences, visible to reviewers only
    created_at: datetime
    decided_at: datetime | None = None
    reviewer_id: str | None = Field(None, max_length=100)
    note: str | None = Field(None, max_length=2000)  # may be shown to the user; never logged
    replacement_text: str | None = Field(None, max_length=3000)  # replacement overview (analysis reports only)
    events: list[ReviewEvent] = []