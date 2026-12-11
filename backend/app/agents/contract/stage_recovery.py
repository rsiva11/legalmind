
"""Controlled recovery of individual contract extraction stages."""

import asyncio
import logging
import time

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel

from app.llm.structured_output import (
    OutputTruncated,
    StructuredOutputError,
)


logger = logging.getLogger(__name__)


StageName = Literal[
    "facts",
    "clauses",
    "obligations",
]

StageStatus = Literal[
    "completed",
    "failed",
    "skipped",
]

StageError = Literal[
    "output_truncated",
    "invalid_structured_output",
    "no_evidence",
]


SchemaT = TypeVar(
    "SchemaT",
    bound=BaseModel,
)


class ExtractionUnavailableError(RuntimeError):
    """No usable contract extraction stage completed."""


@dataclass(frozen=True, slots=True)
class StageOutcome(Generic[SchemaT]):
    """Internal result of one extraction stage."""

    stage: StageName

    status: StageStatus

    output: SchemaT | None

    duration_ms: int

    error_code: StageError | None = None

    @property
    def completed(self) -> bool:
        return (
            self.status == "completed"
            and self.output is not None
        )


async def recover_stage(
    *,
    stage: StageName,
    schema: type[SchemaT],
    operation: Callable[[], Awaitable[SchemaT]],
) -> StageOutcome[SchemaT]:
    """Run one extraction stage with narrow failure recovery.

    Only exhausted structured-output failures are recoverable.

    Provider failures, authorization errors, request-budget
    failures, programming errors and cancellation propagate
    to the workflow.
    """

    started = time.perf_counter()

    def elapsed_ms() -> int:
        return int(
            (
                time.perf_counter()
                - started
            ) * 1000
        )

    try:
        result = await operation()

        if not isinstance(result, schema):
            raise TypeError(
                "Unexpected extraction output schema"
            )

    except asyncio.CancelledError:
        raise

    except StructuredOutputError as exc:

        error_code: StageError = (
            "output_truncated"
            if isinstance(exc, OutputTruncated)
            else "invalid_structured_output"
        )

        duration = elapsed_ms()

        logger.warning(
            "Contract extraction stage unavailable: "
            "stage=%s error_code=%s duration_ms=%d",
            stage,
            error_code,
            duration,
        )

        return StageOutcome(
            stage=stage,
            status="failed",
            output=None,
            duration_ms=duration,
            error_code=error_code,
        )

    return StageOutcome(
        stage=stage,
        status="completed",
        output=result,
        duration_ms=elapsed_ms(),
    )


def skipped_stage(
    stage: StageName,
) -> StageOutcome:
    """Represent a stage that could not run without evidence."""

    return StageOutcome(
        stage=stage,
        status="skipped",
        output=None,
        duration_ms=0,
        error_code="no_evidence",
    )


def require_usable_extraction(
    outcomes: list[StageOutcome],
) -> None:
    """Prevent an entirely failed extraction from continuing."""

    if not any(
        outcome.completed
        for outcome in outcomes
    ):
        raise ExtractionUnavailableError(
            "No contract extraction stage completed"
        )


def merge_completed_outputs(
    outcomes: list[StageOutcome],
) -> dict:
    """Merge only successfully validated stage outputs.

    Failed stages are not populated with fabricated findings.
    Completeness metadata must accompany the merged output.
    """

    require_usable_extraction(outcomes)

    merged: dict = {}

    seen_stages: set[StageName] = set()

    for outcome in outcomes:

        if outcome.stage in seen_stages:
            raise ValueError(
                "Duplicate extraction stage outcome"
            )

        seen_stages.add(outcome.stage)

        if not outcome.completed:
            continue

        if outcome.output is None:
            raise RuntimeError(
                "Completed extraction output is missing"
            )

        payload = outcome.output.model_dump()

        if merged.keys() & payload.keys():
            raise ValueError(
                "Overlapping extraction stage fields"
            )

        merged.update(payload)

    return merged
