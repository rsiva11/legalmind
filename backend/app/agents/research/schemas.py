
"""Input and output schemas for legal reference research."""

from typing import Literal

from pydantic import BaseModel, Field

from app.guardrails.result import GuardrailFinding
from app.guardrails.tool_guardrail import ToolCallRecord
from app.schemas.knowledge import KnowledgePassage, SourceRef


class ResearchInput(BaseModel):
    question: str = Field(
        min_length=1,
        max_length=2000,
    )

    jurisdiction: str | None = Field(
        default=None,
        pattern=r"^[A-Z]{2}$",
        description="Requested legal jurisdiction",
    )


class ResearchResult(BaseModel):
    """Stored research output without the user's original question."""

    status: Literal[
        "found",
        "not_found",
        "unavailable",
    ]

    unavailable_reason: str | None = None

    passages: list[KnowledgePassage] = Field(
        default_factory=list
    )

    sources: list[SourceRef] = Field(
        default_factory=list
    )

    context: str = ""

    truncated: bool = False
    withheld_count: int = 0
    dropped_count: int = 0

    tool_calls: list[ToolCallRecord] = Field(
        default_factory=list
    )

    findings: list[GuardrailFinding] = Field(
        default_factory=list
    )
