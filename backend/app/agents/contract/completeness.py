
"""Explicit contract extraction completeness metadata."""

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.agents.contract.stage_recovery import (
    StageError,
    StageName,
    StageOutcome,
    StageStatus,
)


EXPECTED_STAGES = (
    "facts",
    "clauses",
    "obligations",
)


CompletenessStatus = Literal[
    "complete",
    "partial",
    "unavailable",
    "unknown",
]


class ExtractionStageSummary(BaseModel):
    """Serializable extraction-stage execution metadata."""

    stage: StageName

    status: StageStatus

    duration_ms: int = Field(
        default=0,
        ge=0,
    )

    error_code: StageError | None = None

    @model_validator(mode="after")
    def validate_outcome(self):

        if (
            self.status == "completed"
            and self.error_code is not None
        ):
            raise ValueError(
                "Completed stage cannot contain an error"
            )

        if (
            self.status != "completed"
            and self.error_code is None
        ):
            raise ValueError(
                "Incomplete stage requires an error code"
            )

        return self


class ExtractionCompleteness(BaseModel):
    """Extraction execution coverage, not legal coverage."""

    stages: list[ExtractionStageSummary] = Field(
        default_factory=list,
        max_length=3,
    )

    context_truncated: bool = False

    dropped_unverified: int = Field(
        default=0,
        ge=0,
    )

    evidence_count: int = Field(
        default=0,
        ge=0,
    )

    @model_validator(mode="after")
    def validate_stages(self):

        names = [
            stage.stage
            for stage in self.stages
        ]

        if len(names) != len(set(names)):
            raise ValueError(
                "Duplicate extraction stage metadata"
            )

        if self.stages and set(names) != set(
            EXPECTED_STAGES
        ):
            raise ValueError(
                "All required extraction stages "
                "must be represented"
            )

        return self

    @property
    def completed_stages(self) -> list[StageName]:

        return [
            stage.stage
            for stage in self.stages
            if stage.status == "completed"
        ]

    @property
    def incomplete_stages(self) -> list[StageName]:

        completed = set(
            self.completed_stages
        )

        return [
            stage
            for stage in EXPECTED_STAGES
            if stage not in completed
        ]

    @property
    def stage_coverage(self) -> float:
        """Share of extraction stages completed."""

        return (
            len(self.completed_stages)
            / len(EXPECTED_STAGES)
        )

    @property
    def status(self) -> CompletenessStatus:

        if not self.stages:
            return "unknown"

        if (
            self.evidence_count == 0
            or not self.completed_stages
        ):
            return "unavailable"

        if (
            self.incomplete_stages
            or self.context_truncated
            or self.dropped_unverified > 0
        ):
            return "partial"

        return "complete"

    @property
    def requires_review(self) -> bool:

        return self.status != "complete"

    def limitations(self) -> list[str]:
        """Generate reader-facing extraction limitations."""

        messages: list[str] = []

        if not self.stages:
            messages.append(
                "Extraction completeness was not recorded."
            )

            return messages

        stage_messages = {
            "facts": (
                "Contract facts and party identification "
                "could not be fully assessed."
            ),
            "clauses": (
                "Contractual clause extraction "
                "could not be completed."
            ),
            "obligations": (
                "Party-wise contractual obligations "
                "could not be fully assessed."
            ),
        }

        for stage in self.incomplete_stages:
            messages.append(
                stage_messages[stage]
            )

        if self.context_truncated:
            messages.append(
                "Retrieved document context was truncated."
            )

        if self.dropped_unverified:
            messages.append(
                f"{self.dropped_unverified} extracted "
                "finding(s) were excluded because "
                "supporting evidence was insufficient."
            )

        if self.evidence_count == 0:
            messages.append(
                "No document evidence was available "
                "for extraction."
            )

        return messages


def build_completeness(
    outcomes: list[StageOutcome],
    *,
    context_truncated: bool,
    dropped_unverified: int,
    evidence_count: int,
) -> ExtractionCompleteness:
    """Convert internal outcomes to persisted metadata."""

    return ExtractionCompleteness(
        stages=[
            ExtractionStageSummary(
                stage=outcome.stage,
                status=outcome.status,
                duration_ms=outcome.duration_ms,
                error_code=outcome.error_code,
            )
            for outcome in outcomes
        ],
        context_truncated=context_truncated,
        dropped_unverified=dropped_unverified,
        evidence_count=evidence_count,
    )
