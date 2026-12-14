"""Release-safe, job-local progress for full contract analysis.

Only fixed stage identifiers, lifecycle states and timing are recorded.
No contract text, model output, prompts, errors or findings are exposed.
"""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator, Literal

from pydantic import BaseModel, Field

StageId = Literal[
    "preparation", "contract", "research", "compliance", "risk",
    "verification", "verified_evaluation", "summary", "final_screening",
]
StageStatus = Literal[
    "pending", "running", "completed", "failed", "skipped",
    "interrupted", "not_run",
]
JobProgressStatus = Literal["queued", "running", "completed", "failed", "timed_out"]

STAGE_IDS: tuple[StageId, ...] = (
    "preparation", "contract", "research", "compliance", "risk",
    "verification", "verified_evaluation", "summary", "final_screening",
)
TERMINAL = frozenset({"completed", "failed", "timed_out"})


def _now() -> datetime:
    return datetime.now(timezone.utc)


class StageProgress(BaseModel):
    stage_id: StageId
    status: StageStatus = "pending"
    started_at: datetime | None = None
    finished_at: datetime | None = None


class AnalysisProgressSnapshot(BaseModel):
    job_status: JobProgressStatus
    stages: list[StageProgress] = Field(default_factory=list)


class AnalysisProgress(BaseModel):
    stages: list[StageProgress] = Field(default_factory=list)

    @classmethod
    def create(cls, *, include_research: bool) -> AnalysisProgress:
        return cls(stages=[
            StageProgress(
                stage_id=stage_id,
                status="skipped" if stage_id == "research" and not include_research else "pending",
            )
            for stage_id in STAGE_IDS
        ])

    @contextmanager
    def track(self, stage_id: str) -> Iterator[StageProgress | None]:
        """Track one operation; parallel agents update distinct records."""
        stage = next((s for s in self.stages if s.stage_id == stage_id), None)
        if stage is None or stage.status != "pending":
            yield None
            return

        stage.status = "running"
        stage.started_at = _now()
        try:
            yield stage
        except asyncio.CancelledError:
            stage.status = "interrupted"
            raise
        except Exception:
            stage.status = "failed"
            raise
        else:
            if stage.status == "running":
                stage.status = "completed"
        finally:
            stage.finished_at = _now()

    def snapshot(self, job_status: JobProgressStatus) -> AnalysisProgressSnapshot:
        # Do not expose mutable workflow state or invent completion on failure.
        stages = [stage.model_copy(deep=True) for stage in self.stages]
        if job_status in TERMINAL:
            for stage in stages:
                if stage.status == "running":
                    stage.status = "interrupted"
                elif stage.status == "pending":
                    stage.status = "not_run"
        return AnalysisProgressSnapshot(job_status=job_status, stages=stages)


@contextmanager
def track_stage(state, stage_id: str) -> Iterator[StageProgress | None]:
    progress = state.analysis_progress
    if progress is None:
        yield None
        return
    with progress.track(stage_id) as stage:
        yield stage
