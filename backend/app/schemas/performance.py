
"""Performance profiling response schemas."""

from typing import Literal

from pydantic import BaseModel, Field


class AgentPerformance(BaseModel):

    agent: str

    status: Literal["ok", "failed"]

    duration_ms: int = Field(ge=0)

    llm_calls: int = Field(ge=0)

    tokens: int = Field(ge=0)

    error_type: str | None = None


class PerformanceBottleneck(BaseModel):

    component: str

    duration_ms: int = Field(ge=0)

    recommendation: str


class JobPerformanceReport(BaseModel):

    job_id: str

    workflow: str

    status: str

    trace_id: str | None = None

    queue_wait_ms: int | None = None

    execution_ms: int | None = None

    end_to_end_ms: int | None = None

    workflow_duration_ms: int | None = None

    total_agent_duration_ms: int = Field(
        default=0,
        ge=0,
    )

    total_llm_calls: int = Field(
        default=0,
        ge=0,
    )

    total_tokens: int = Field(
        default=0,
        ge=0,
    )

    target_duration_ms: int = Field(
        default=60000,
        gt=0,
    )

    target_met: bool | None = None

    agents: list[AgentPerformance] = Field(
        default_factory=list,
    )

    bottlenecks: list[PerformanceBottleneck] = Field(
        default_factory=list,
    )

    limitations: list[str] = Field(
        default_factory=list,
    )
