
"""Persistent workflow performance profiling."""

from __future__ import annotations

from datetime import datetime

from app.orchestration.task_manager import Job
from app.schemas.performance import (
    AgentPerformance,
    JobPerformanceReport,
    PerformanceBottleneck,
)
from app.utils.time_utils import utc_now


TARGET_DURATION_MS = 60000

TERMINAL_STATUSES = frozenset({
    "completed",
    "failed",
    "timed_out",
})


AGENT_RECOMMENDATIONS = {
    "contract": (
        "Inspect extraction-stage token usage, "
        "structured-output retries and Groq admission "
        "waiting times."
    ),
    "verification": (
        "Inspect semantic batch concurrency, "
        "token capacity and verification coverage."
    ),
    "research": (
        "Inspect embedding generation and legal "
        "knowledge retrieval latency."
    ),
    "risk": (
        "Inspect optional candidate-risk inference "
        "and provider waiting time."
    ),
    "compliance": (
        "Inspect deterministic rule evaluation "
        "and rule configuration loading."
    ),
    "summary": (
        "Inspect summary construction, evidence "
        "projection and report serialization."
    ),
    "retrieval": (
        "Inspect embedding generation, vector "
        "search and database response times."
    ),
}


def _duration_ms(
    started: datetime | None,
    finished: datetime | None,
) -> int | None:

    if started is None or finished is None:
        return None

    elapsed = (
        finished - started
    ).total_seconds()

    if elapsed < 0:
        return None

    return int(elapsed * 1000)


class PerformanceService:
    """Calculate job-level performance diagnostics.

    This service performs no inference, modifies no
    persisted analysis and does not expose contract
    contents or evidence quotations.
    """

    def build_report(
        self,
        job: Job,
        *,
        now: datetime | None = None,
    ) -> JobPerformanceReport:

        current_time = (
            now
            if now is not None
            else utc_now()
        )

        terminal = (
            job.status in TERMINAL_STATUSES
        )

        endpoint = (
            job.finished_at
            if terminal
            else current_time
        )

        queue_endpoint = (
            job.started_at
            if job.started_at is not None
            else endpoint
        )

        queue_wait_ms = _duration_ms(
            job.created_at,
            queue_endpoint,
        )

        execution_ms = _duration_ms(
            job.started_at,
            endpoint,
        )

        end_to_end_ms = _duration_ms(
            job.created_at,
            endpoint,
        )

        state = job.result

        agents: list[AgentPerformance] = []

        limitations: list[str] = [
            (
                "Concurrent agent durations overlap "
                "and must not be summed to estimate "
                "end-to-end latency."
            ),
            (
                "Job timing excludes document upload, "
                "ingestion, frontend polling, PDF export "
                "and subsequent human review."
            ),
            (
                "Agent durations include provider waiting, "
                "inference and local processing. Inspect "
                "the associated trace to separate them."
            ),
        ]

        if state is not None:

            agents = [
                AgentPerformance(
                    agent=step.agent,
                    status=step.status,
                    duration_ms=step.duration_ms,
                    llm_calls=step.llm_calls,
                    tokens=step.tokens,
                    error_type=step.error_type,
                )
                for step in state.steps
            ]

        else:

            limitations.append(
                "Agent execution details are not "
                "available for this job yet."
            )

        if job.trace_id is None:

            limitations.append(
                "No correlated telemetry trace "
                "is available."
            )

        if end_to_end_ms is None:

            limitations.append(
                "Complete job lifecycle timestamps "
                "are unavailable or inconsistent."
            )

        if not terminal:

            limitations.append(
                "The reported durations are provisional "
                "because the job is still active."
            )

        bottlenecks = self._identify_bottlenecks(
            agents=agents,
            queue_wait_ms=queue_wait_ms,
        )

        return JobPerformanceReport(
            job_id=job.job_id,
            workflow=job.workflow,
            status=job.status,
            trace_id=job.trace_id,
            queue_wait_ms=queue_wait_ms,
            execution_ms=execution_ms,
            end_to_end_ms=end_to_end_ms,
            workflow_duration_ms=(
                state.duration_ms
                if state is not None
                else None
            ),
            total_agent_duration_ms=sum(
                agent.duration_ms
                for agent in agents
            ),
            total_llm_calls=sum(
                agent.llm_calls
                for agent in agents
            ),
            total_tokens=sum(
                agent.tokens
                for agent in agents
            ),
            target_duration_ms=TARGET_DURATION_MS,
            target_met=(
                end_to_end_ms <= TARGET_DURATION_MS
                if (
                    job.status == "completed"
                    and end_to_end_ms is not None
                )
                else None
            ),
            agents=agents,
            bottlenecks=bottlenecks,
            limitations=limitations,
        )

    @staticmethod
    def _identify_bottlenecks(
        *,
        agents: list[AgentPerformance],
        queue_wait_ms: int | None,
    ) -> list[PerformanceBottleneck]:

        candidates: list[
            PerformanceBottleneck
        ] = []

        if (
            queue_wait_ms is not None
            and queue_wait_ms >= 5000
        ):

            candidates.append(
                PerformanceBottleneck(
                    component="job_queue",
                    duration_ms=queue_wait_ms,
                    recommendation=(
                        "Inspect concurrent job capacity, "
                        "duplicate submissions and "
                        "provider quota before increasing "
                        "worker concurrency."
                    ),
                )
            )

        for agent in agents:

            if agent.duration_ms < 1000:
                continue

            recommendation = (
                AGENT_RECOMMENDATIONS.get(
                    agent.agent,
                    (
                        "Inspect the correlated telemetry "
                        "span for this execution stage."
                    ),
                )
            )

            candidates.append(
                PerformanceBottleneck(
                    component=agent.agent,
                    duration_ms=agent.duration_ms,
                    recommendation=recommendation,
                )
            )

        return sorted(
            candidates,
            key=lambda item: item.duration_ms,
            reverse=True,
        )[:5]
