
"""Budget-aware concurrent semantic verification."""

from __future__ import annotations

import asyncio
import logging
import time

from dataclasses import dataclass, field

from app.agents.verification.agent import (
    Claim,
    SemanticBatch,
    SemanticExecution,
    VerificationAgent,
    _merge_verdicts,
    _next_batch,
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


@dataclass
class BatchResult:

    batch: SemanticBatch

    verdicts: dict[str, SemanticVerdict] = field(
        default_factory=dict
    )

    error_type: str | None = None

    duration_ms: int = 0

    @property
    def successful(self) -> bool:
        return self.error_type is None


def _request_capacity() -> int | None:
    """Return available request-wide token capacity."""

    tracker = get_tracker()

    if tracker is None:
        return None

    return tracker.remaining_tokens


def _provider_capacity() -> int | None:
    """Return the maximum locally permitted call size."""

    limiter = get_limiter()

    if limiter.limit <= 0:
        return None

    return limiter.limit


def _batch_capacity(
    request_capacity: int | None,
    provider_capacity: int | None,
) -> int | None:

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


class OptimizedVerificationAgent(
    VerificationAgent
):
    """Run independent evidence checks concurrently."""

    description = (
        "Budget-aware concurrent contractual "
        "semantic verification"
    )

    async def _execute_batch(
        self,
        batch: SemanticBatch,
    ) -> BatchResult:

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
                duration_ms=int(
                    (
                        time.perf_counter() - started
                    ) * 1000
                ),
            )

        except asyncio.CancelledError:
            raise

        except TokenBudgetExceeded:

            error_type = "TokenBudgetExceeded"

        except Exception as exc:

            error_type = type(exc).__name__

        duration_ms = int(
            (time.perf_counter() - started) * 1000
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

        execution = SemanticExecution(
            verdicts={},
            issues=[],
        )

        if not claims:
            return execution

        started = time.perf_counter()

        concurrency = (
            get_settings()
            .verification_max_parallel_batches
        )

        offset = 0
        wave_number = 0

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

                batch = _next_batch(
                    claims,
                    offset,
                    capacity,
                )

                if batch is None:

                    if wave:

                        # The current wave is full.
                        # Preserve the claim for the
                        # next wave after reconciliation.
                        break

                    # This claim cannot fit even when
                    # the current wave is empty.
                    execution.skipped_items += 1

                    offset += 1

                    continue

                wave.append(batch)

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

            execution.attempted_batches += (
                len(wave)
            )

            logger.info(
                "Verification wave started: "
                "wave=%d batches=%d claims=%d "
                "estimated_tokens=%d",
                wave_number,
                len(wave),
                sum(
                    len(batch.claims)
                    for batch in wave
                ),
                sum(
                    batch.estimated_tokens
                    for batch in wave
                ),
            )

            # Bounded concurrency and cancellation-safe
            # sibling task management.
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

            # Preserve deterministic merge order.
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
                    "items=%d successful=%s "
                    "duration_ms=%d error_type=%s",
                    len(result.batch.claims),
                    result.successful,
                    result.duration_ms,
                    result.error_type,
                )

            # The next iteration reads the reconciled
            # request budget. A failed batch cannot
            # authorize any unverified finding.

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
                        "receive a valid semantic "
                        "verdict and were withheld"
                    ),
                )
            )

        logger.info(
            "Concurrent semantic verification completed: "
            "claims=%d verdicts=%d "
            "attempted_batches=%d "
            "completed_batches=%d "
            "failed_batches=%d "
            "skipped_items=%d waves=%d "
            "concurrency=%d duration_ms=%d",
            len(claims),
            len(execution.verdicts),
            execution.attempted_batches,
            execution.completed_batches,
            execution.failed_batches,
            execution.skipped_items,
            wave_number,
            concurrency,
            int(
                (
                    time.perf_counter() - started
                ) * 1000
            ),
        )

        return execution
