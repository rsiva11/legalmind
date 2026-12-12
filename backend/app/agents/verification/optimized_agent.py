
"""Concurrent, budget-aware semantic verification."""

from __future__ import annotations

import asyncio
import logging
import time

from dataclasses import dataclass, field

from app.agents.verification.agent import (
    MAX_BATCH_ITEMS,
    Claim,
    SemanticBatch,
    SemanticExecution,
    VerificationAgent,
    _merge_verdicts,
    _prepare_batch,
    _warning,
)
from app.agents.verification.schemas import (
    SemanticDraft,
    SemanticVerdict,
)
from app.config import get_settings
from app.llm.groq_client import get_limiter
from app.llm.token_manager import (
    TokenBudgetExceeded,
    get_tracker,
)


logger = logging.getLogger(__name__)


@dataclass(slots=True)
class BatchResult:
    """Result of an independently executed semantic batch."""

    batch: SemanticBatch

    verdicts: dict[str, SemanticVerdict] = field(
        default_factory=dict
    )

    error_type: str | None = None

    duration_ms: int = 0

    @property
    def successful(self) -> bool:

        return self.error_type is None


@dataclass(slots=True)
class PlanningMetrics:
    """Request-local batch planning diagnostics."""

    candidate_builds: int = 0

    fast_path_hits: int = 0

    binary_searches: int = 0

    duration_ms: float = 0.0


def _elapsed_ms(
    started: float,
) -> int:

    return max(
        0,
        int(
            (time.perf_counter() - started)
            * 1000
        ),
    )


def _request_capacity() -> int | None:
    """Return the remaining request-wide token budget."""

    tracker = get_tracker()

    return (
        tracker.remaining_tokens
        if tracker is not None
        else None
    )


def _provider_capacity() -> int | None:
    """Return the maximum permitted provider reservation."""

    limiter = get_limiter()

    return (
        limiter.limit
        if limiter.limit > 0
        else None
    )


def _batch_capacity(
    request_capacity: int | None,
    provider_capacity: int | None,
) -> int | None:
    """Combine request-wide and provider call constraints."""

    capacities = [
        capacity
        for capacity in (
            request_capacity,
            provider_capacity,
        )
        if capacity is not None
    ]

    return (
        min(capacities)
        if capacities
        else None
    )


class SemanticBatchPlanner:
    """Select the largest admissible consecutive claim batch.

    Uses the existing authoritative prompt builder and
    token estimator.

    Planning is request-local. Contract evidence and
    generated prompts are never cached across requests.
    """

    def __init__(self) -> None:

        self.metrics = PlanningMetrics()

    def _build(
        self,
        claims: list[Claim],
        offset: int,
        count: int,
    ) -> SemanticBatch:

        self.metrics.candidate_builds += 1

        return _prepare_batch(
            claims[offset:offset + count]
        )

    def next_batch(
        self,
        claims: list[Claim],
        offset: int,
        capacity: int | None,
    ) -> SemanticBatch | None:
        """Find the largest batch fitting the available budget.

        Adding claims increases the serialized prompt length
        and cannot decrease the existing output-token budget.
        This permits binary search without changing the
        original greedy batch selection behavior.
        """

        started = time.perf_counter()

        try:

            return self._select(
                claims,
                offset,
                capacity,
            )

        finally:

            self.metrics.duration_ms += (
                time.perf_counter() - started
            ) * 1000

    def _select(
        self,
        claims: list[Claim],
        offset: int,
        capacity: int | None,
    ) -> SemanticBatch | None:

        if offset < 0:

            raise ValueError(
                "Claim offset cannot be negative"
            )

        remaining = len(claims) - offset

        if remaining <= 0:
            return None

        if capacity is not None and capacity <= 0:
            return None

        maximum_count = min(
            remaining,
            MAX_BATCH_ITEMS,
        )

        # Fast path:
        # Most unconstrained batches require only one
        # prompt construction and token estimate.
        largest = self._build(
            claims,
            offset,
            maximum_count,
        )

        if (
            capacity is None
            or largest.estimated_tokens <= capacity
        ):

            self.metrics.fast_path_hits += 1

            return largest

        if maximum_count == 1:
            return None

        # Constrained path:
        # Locate the largest admissible prefix.
        self.metrics.binary_searches += 1

        low = 1

        high = maximum_count - 1

        accepted: SemanticBatch | None = None

        while low <= high:

            count = (
                low + high
            ) // 2

            candidate = self._build(
                claims,
                offset,
                count,
            )

            if candidate.estimated_tokens <= capacity:

                accepted = candidate

                low = count + 1

            else:

                high = count - 1

        return accepted


class OptimizedVerificationAgent(
    VerificationAgent
):
    """Concurrent semantic verification with efficient planning."""

    description = (
        "Budget-aware concurrent contractual verification "
        "with optimized semantic batch planning"
    )

    async def _execute_batch(
        self,
        batch: SemanticBatch,
    ) -> BatchResult:
        """Execute and validate one independent batch."""

        started = time.perf_counter()

        try:

            draft = await self.ask_structured(
                batch.messages,
                SemanticDraft,
                max_tokens=batch.output_tokens,
                max_attempts=1,
            )

            verdicts = _merge_verdicts(
                batch,
                draft,
            )

            return BatchResult(
                batch=batch,
                verdicts=verdicts,
                duration_ms=_elapsed_ms(
                    started
                ),
            )

        except asyncio.CancelledError:
            raise

        except TokenBudgetExceeded:

            error_type = "TokenBudgetExceeded"

        except Exception as exc:

            error_type = type(exc).__name__

        duration_ms = _elapsed_ms(
            started
        )

        logger.warning(
            "Semantic batch failed: "
            "items=%d error_type=%s duration_ms=%d",
            len(batch.claims),
            error_type,
            duration_ms,
        )

        return BatchResult(
            batch=batch,
            error_type=error_type,
            duration_ms=duration_ms,
        )

    async def _verify_semantics(
        self,
        claims: list[Claim],
    ) -> SemanticExecution:
        """Verify claims using bounded concurrent batch waves.

        Every scheduled batch respects estimated request
        and provider capacity.

        Missing or invalid verdicts remain subject to
        the inherited fail-closed verification policy.
        """

        execution = SemanticExecution(
            verdicts={},
            issues=[],
        )

        if not claims:
            return execution

        started = time.perf_counter()

        planner = SemanticBatchPlanner()

        concurrency = (
            get_settings()
            .verification_max_parallel_batches
        )

        offset = 0

        wave_number = 0

        total_estimated_tokens = 0

        while offset < len(claims):

            remaining = _request_capacity()

            provider_capacity = (
                _provider_capacity()
            )

            if (
                remaining is not None
                and remaining <= 0
            ):

                execution.skipped_items += (
                    len(claims) - offset
                )

                break

            wave: list[SemanticBatch] = []

            while (
                len(wave) < concurrency
                and offset < len(claims)
            ):

                capacity = _batch_capacity(
                    remaining,
                    provider_capacity,
                )

                batch = planner.next_batch(
                    claims,
                    offset,
                    capacity,
                )

                if batch is None:

                    if wave:

                        # Preserve the next claim until
                        # the current wave has completed
                        # and reservations are reconciled.
                        break

                    # This individual claim cannot fit
                    # within the available capacity.
                    execution.skipped_items += 1

                    offset += 1

                    continue

                wave.append(
                    batch
                )

                offset += len(
                    batch.claims
                )

                if remaining is not None:

                    remaining -= (
                        batch.estimated_tokens
                    )

            if not wave:
                continue

            wave_number += 1

            execution.attempted_batches += len(
                wave
            )

            wave_estimated_tokens = sum(
                batch.estimated_tokens
                for batch in wave
            )

            total_estimated_tokens += (
                wave_estimated_tokens
            )

            logger.info(
                "Verification wave started: "
                "wave=%d batches=%d claims=%d "
                "estimated_tokens=%d "
                "candidate_builds=%d",
                wave_number,
                len(wave),
                sum(
                    len(batch.claims)
                    for batch in wave
                ),
                wave_estimated_tokens,
                planner.metrics.candidate_builds,
            )

            async with asyncio.TaskGroup() as group:

                tasks = [
                    group.create_task(
                        self._execute_batch(batch),
                        name=(
                            f"verification:"
                            f"{wave_number}:{index}"
                        ),
                    )
                    for index, batch in enumerate(
                        wave,
                        start=1,
                    )
                ]

            # Merge in original batch order, not task
            # completion order, for deterministic output.
            for task in tasks:

                result = task.result()

                if result.successful:

                    execution.completed_batches += 1

                    execution.verdicts.update(
                        result.verdicts
                    )

                else:

                    execution.failed_batches += 1

                logger.info(
                    "Verification batch completed: "
                    "items=%d verdicts=%d "
                    "successful=%s duration_ms=%d "
                    "error_type=%s",
                    len(result.batch.claims),
                    len(result.verdicts),
                    result.successful,
                    result.duration_ms,
                    result.error_type,
                )

            # Actual request capacity is recalculated
            # after all sibling reservations settle.

        missing = (
            len(claims)
            - len(execution.verdicts)
        )

        if execution.failed_batches:

            execution.issues.append(
                _warning(
                    "semantic_batch_failed",
                    (
                        f"{execution.failed_batches} "
                        "semantic verification "
                        "batch(es) failed"
                    ),
                )
            )

        if execution.skipped_items:

            execution.issues.append(
                _warning(
                    "semantic_budget_limited",
                    (
                        f"{execution.skipped_items} "
                        "claim(s) could not be scheduled "
                        "within the available token limits"
                    ),
                )
            )

        if missing:

            execution.issues.append(
                _warning(
                    "semantic_coverage_incomplete",
                    (
                        f"{missing} claim(s) did not "
                        "receive a valid semantic verdict "
                        "and were withheld"
                    ),
                )
            )

        logger.info(
            "Concurrent semantic verification completed: "
            "claims=%d verdicts=%d "
            "attempted_batches=%d completed_batches=%d "
            "failed_batches=%d skipped_items=%d "
            "waves=%d concurrency=%d "
            "estimated_tokens=%d "
            "candidate_builds=%d fast_path_hits=%d "
            "binary_searches=%d planning_ms=%.2f "
            "duration_ms=%d",
            len(claims),
            len(execution.verdicts),
            execution.attempted_batches,
            execution.completed_batches,
            execution.failed_batches,
            execution.skipped_items,
            wave_number,
            concurrency,
            total_estimated_tokens,
            planner.metrics.candidate_builds,
            planner.metrics.fast_path_hits,
            planner.metrics.binary_searches,
            planner.metrics.duration_ms,
            _elapsed_ms(started),
        )

        return execution
