
"""Reliable background workflow execution and job lifecycle."""

from __future__ import annotations

import asyncio
import logging
import math
import time

from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any, Literal, Protocol

from opentelemetry.trace import Status, StatusCode
from pydantic import BaseModel, Field
from pymongo.errors import (
    AutoReconnect,
    ConnectionFailure,
    NetworkTimeout,
    ServerSelectionTimeoutError,
)

from app.config import get_settings
from app.observability.tracing import (
    get_current_trace_id,
    trace_async_span,
)
from app.orchestration.analysis_progress import AnalysisProgressSnapshot
from app.orchestration.state import (
    Workflow,
    WorkflowState,
)
from app.orchestration.workflow import run_workflow
from app.utils.time_utils import utc_now


logger = logging.getLogger(__name__)


JobStatus = Literal[
    "queued",
    "running",
    "completed",
    "failed",
    "timed_out",
]


TERMINAL_STATUSES = frozenset({
    "completed",
    "failed",
    "timed_out",
})

PERSISTENCE_RETRY_DELAYS = (
    0.25,
    0.75,
)

RETRYABLE_DATABASE_ERRORS = (
    AutoReconnect,
    ConnectionFailure,
    NetworkTimeout,
    ServerSelectionTimeoutError,
)


class JobStore(Protocol):

    async def save(
        self,
        job_id: str,
        doc: dict,
    ) -> None: ...

    async def get(
        self,
        job_id: str,
    ) -> dict | None: ...

    async def create_or_get_active(
        self,
        job_id: str,
        doc: dict,
    ) -> tuple[str, bool]: ...

    async def fail_orphans(
        self,
        finished_at: str,
    ) -> int: ...


class Job(BaseModel):

    job_id: str

    workflow: Workflow

    document_id: str | None = None

    initiator_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
    )

    active_dedupe_key: str | None = Field(
        default=None,
        pattern=r"^[a-f0-9]{64}$",
    )

    trace_id: str | None = Field(
        default=None,
        pattern=r"^[a-f0-9]{32}$",
    )

    status: JobStatus = "queued"

    created_at: datetime

    started_at: datetime | None = None

    finished_at: datetime | None = None

    failed_step: str | None = None

    result: WorkflowState | None = None

    # Transient, read-only public metadata; never persisted as part of Job.
    live_progress: AnalysisProgressSnapshot | None = Field(default=None, exclude=True)


def _elapsed_ms(started: float) -> int:

    return max(
        0,
        int(
            (time.perf_counter() - started)
            * 1000
        ),
    )


def _datetime_duration_ms(
    started: datetime | None,
    finished: datetime | None,
) -> int | None:

    if started is None or finished is None:
        return None

    return max(
        0,
        int(
            (finished - started).total_seconds()
            * 1000
        ),
    )


class TaskManager:
    """Manage persistent, single-instance workflow execution.

    Guarantees:
    - Atomic admission for duplicate analysis jobs.
    - Cancellation-safe submission.
    - Bounded concurrent execution.
    - Independent queue and execution timing.
    - Bounded transient persistence retries.
    - Graceful shutdown of admitted jobs.
    - Existing human-review callback integration.

    Distributed deployments require separate worker
    ownership and lease-based orphan recovery.
    """

    def __init__(
        self,
        store: JobStore,
        *,
        runner: Any = run_workflow,
        max_concurrent: int | None = None,
        timeout_seconds: float | None = None,
        on_finished: Callable[
            [Job],
            Awaitable[None],
        ] | None = None,
    ) -> None:

        settings = get_settings()

        concurrency = (
            settings.max_concurrent_jobs
            if max_concurrent is None
            else max_concurrent
        )

        if (
            isinstance(concurrency, bool)
            or not isinstance(concurrency, int)
            or concurrency <= 0
        ):
            raise ValueError(
                "Maximum concurrent jobs must be "
                "a positive integer"
            )

        timeout = (
            settings.workflow_timeout_seconds
            if timeout_seconds is None
            else timeout_seconds
        )

        if (
            isinstance(timeout, bool)
            or not math.isfinite(timeout)
            or timeout <= 0
        ):
            raise ValueError(
                "Workflow timeout must be "
                "finite and positive"
            )

        self._store = store
        self._runner = runner
        self._on_finished = on_finished

        self._sem = asyncio.Semaphore(
            concurrency
        )

        self._timeout = float(timeout)

        self._closing = False

        self._admissions: set[
            asyncio.Task[str]
        ] = set()

        self._tasks: set[
            asyncio.Task[None]
        ] = set()

        # Track jobs independently of task startup.
        # A task cancelled before its first execution
        # can still be finalized during shutdown.
        self._active_jobs: dict[
            str,
            tuple[Job, WorkflowState],
        ] = {}

    async def submit(
        self,
        state: WorkflowState,
        deps: Any = None,
        *,
        active_dedupe_key: str | None = None,
    ) -> str:
        """Submit a workflow without orphaning admitted jobs.

        Cancellation of the HTTP request does not interrupt
        the internal persistence-and-scheduling operation.
        """

        if self._closing:
            raise RuntimeError(
                "Task manager is shutting down"
            )

        if active_dedupe_key is not None:

            if (
                state.workflow != "full_analysis"
                or not state.document_id
                or not state.initiator_id
            ):
                raise ValueError(
                    "Invalid deduplicated workflow"
                )

        admission = asyncio.create_task(
            self._admit(
                state,
                deps,
                active_dedupe_key=active_dedupe_key,
            ),
            name=f"admission-{state.request_id}",
        )

        self._admissions.add(
            admission
        )

        admission.add_done_callback(
            self._on_admission_done
        )

        # A disconnected client must not cancel a job
        # after MongoDB has already accepted admission.
        return await asyncio.shield(
            admission
        )

    async def _admit(
        self,
        state: WorkflowState,
        deps: Any,
        *,
        active_dedupe_key: str | None,
    ) -> str:
        """Persist and schedule exactly one admitted job."""

        job = Job(
            job_id=state.request_id,
            workflow=state.workflow,
            document_id=state.document_id,
            initiator_id=state.initiator_id,
            active_dedupe_key=active_dedupe_key,
            created_at=utc_now(),
        )

        if active_dedupe_key is not None:

            admitted_id, created = (
                await self._store.create_or_get_active(
                    job.job_id,
                    job.model_dump(mode="json"),
                )
            )

            if not created:

                logger.info(
                    "Existing active analysis reused: "
                    "job_id=%s",
                    admitted_id,
                )

                return admitted_id

            if admitted_id != job.job_id:
                raise RuntimeError(
                    "Unexpected admitted job identity"
                )

        else:

            await self._save(
                job,
                required=True,
            )

        self._active_jobs[job.job_id] = (
            job,
            state,
        )

        if self._closing:

            await self._finalize_interrupted(
                job,
                state,
                reason="server_shutdown",
            )

            raise RuntimeError(
                "Task manager is shutting down"
            )

        task = asyncio.create_task(
            self._run(
                job,
                state,
                deps,
            ),
            name=f"job-{job.job_id}",
        )

        self._tasks.add(task)

        task.add_done_callback(
            self._on_task_done
        )

        return job.job_id

    def _on_admission_done(
        self,
        task: asyncio.Task[str],
    ) -> None:

        self._admissions.discard(
            task
        )

        if task.cancelled():
            return

        error = task.exception()

        if error is not None:

            logger.error(
                "Job admission failed: error_type=%s",
                type(error).__name__,
            )

    def _on_task_done(
        self,
        task: asyncio.Task[None],
    ) -> None:

        self._tasks.discard(
            task
        )

        if task.cancelled():
            return

        error = task.exception()

        if error is not None:

            logger.error(
                "Unhandled job execution failure: "
                "error_type=%s",
                type(error).__name__,
            )

    async def get(
        self,
        job_id: str,
    ) -> Job | None:

        document = await self._store.get(
            job_id
        )

        if document is None:
            return None

        job = Job.model_validate(document)
        if job.workflow == "full_analysis" and job.status in {"queued", "running"}:
            active = self._active_jobs.get(job_id)
            progress = active[1].analysis_progress if active is not None else None
            job.live_progress = (
                progress.snapshot(job.status)
                if progress is not None
                else AnalysisProgressSnapshot(job_status=job.status)
            )

        return job

    async def recover_orphans(
        self,
    ) -> int:
        """Recover jobs interrupted by a previous process.

        Requires a single workflow-executing instance.
        """

        count = await self._store.fail_orphans(
            utc_now().isoformat()
        )

        if count:

            logger.warning(
                "Recovered interrupted jobs: count=%d",
                count,
            )

        return count

    async def wait_all(
        self,
    ) -> None:
        """Wait until admitted work finishes."""

        while self._admissions or self._tasks:

            pending = [
                *self._admissions,
                *self._tasks,
            ]

            await asyncio.gather(
                *pending,
                return_exceptions=True,
            )

    async def shutdown(
        self,
    ) -> None:
        """Stop admission and finalize outstanding jobs."""

        self._closing = True

        # Finish all in-flight database admissions.
        # Newly admitted jobs will observe _closing
        # and persist a failed terminal state.
        if self._admissions:

            await asyncio.gather(
                *list(self._admissions),
                return_exceptions=True,
            )

        tasks = list(
            self._tasks
        )

        for task in tasks:

            task.cancel()

        if tasks:

            await asyncio.gather(
                *tasks,
                return_exceptions=True,
            )

        # Covers tasks cancelled before entering _run,
        # as well as previously failed terminal writes.
        remaining = list(
            self._active_jobs.values()
        )

        for job, state in remaining:

            try:

                if job.status in TERMINAL_STATUSES:

                    await self._save(
                        job,
                        required=True,
                        retry_transient=True,
                    )

                    self._active_jobs.pop(
                        job.job_id,
                        None,
                    )

                else:

                    await self._finalize_interrupted(
                        job,
                        state,
                        reason="server_shutdown",
                    )

            except Exception as exc:

                logger.error(
                    "Shutdown job recovery failed: "
                    "job_id=%s error_type=%s",
                    job.job_id,
                    type(exc).__name__,
                )

        if self._active_jobs:

            logger.critical(
                "Unpersisted jobs remain after shutdown: "
                "count=%d",
                len(self._active_jobs),
            )

    async def _save(
        self,
        job: Job,
        *,
        required: bool = False,
        retry_transient: bool = False,
    ) -> None:
        """Persist a stable job snapshot.

        Retrying an identical replacement by job ID
        is safe within the single-instance architecture.
        """

        document = job.model_dump(
            mode="json"
        )

        delays = (
            PERSISTENCE_RETRY_DELAYS
            if retry_transient
            else ()
        )

        for attempt in range(
            len(delays) + 1
        ):

            try:

                await self._store.save(
                    job.job_id,
                    document,
                )

                return

            except asyncio.CancelledError:
                raise

            except RETRYABLE_DATABASE_ERRORS as exc:

                if attempt < len(delays):

                    logger.warning(
                        "Retrying job persistence: "
                        "job_id=%s status=%s "
                        "attempt=%d error_type=%s",
                        job.job_id,
                        job.status,
                        attempt + 1,
                        type(exc).__name__,
                    )

                    await asyncio.sleep(
                        delays[attempt]
                    )

                    continue

                logger.error(
                    "Job persistence retries exhausted: "
                    "job_id=%s status=%s error_type=%s",
                    job.job_id,
                    job.status,
                    type(exc).__name__,
                )

                if required:
                    raise

                return

            except Exception as exc:

                logger.error(
                    "Job persistence failed: "
                    "job_id=%s status=%s error_type=%s",
                    job.job_id,
                    job.status,
                    type(exc).__name__,
                )

                if required:
                    raise

                return

    async def _notify(
        self,
        job: Job,
    ) -> None:
        """Execute existing post-workflow review processing."""

        if self._on_finished is None:
            return

        try:

            async with trace_async_span(
                "job.post_processing",
                attributes={
                    "request.id": job.job_id,
                    "workflow.name": job.workflow,
                },
            ):

                await self._on_finished(
                    job
                )

        except asyncio.CancelledError:
            raise

        except Exception as exc:

            logger.error(
                "Job post-processing failed: "
                "job_id=%s error_type=%s",
                job.job_id,
                type(exc).__name__,
            )

    async def _persist_terminal(
        self,
        job: Job,
        state: WorkflowState,
    ) -> None:
        """Persist a terminal job and release its identity."""

        if job.status not in TERMINAL_STATUSES:

            raise RuntimeError(
                "Expected terminal job status"
            )

        job.finished_at = (
            job.finished_at
            or utc_now()
        )

        job.failed_step = (
            state.failed_step
        )

        job.result = state

        job.active_dedupe_key = None

        await self._save(
            job,
            required=True,
            retry_transient=True,
        )

        self._active_jobs.pop(
            job.job_id,
            None,
        )

    async def _finalize_interrupted(
        self,
        job: Job,
        state: WorkflowState,
        *,
        reason: str,
    ) -> None:
        """Finalize a job interrupted before normal completion."""

        state.fail(reason)

        job.status = "failed"

        await self._persist_terminal(
            job,
            state,
        )

        logger.info(
            "Interrupted job finalized: "
            "job_id=%s reason=%s",
            job.job_id,
            reason,
        )

    async def _run(
        self,
        job: Job,
        state: WorkflowState,
        deps: Any,
    ) -> None:
        """Execute a job with independent lifecycle timings."""

        async with trace_async_span(
            "job.execute",
            attributes={
                "request.id": job.job_id,
                "workflow.name": job.workflow,
                "document.id": job.document_id,
            },
        ) as span:

            job.trace_id = (
                get_current_trace_id()
            )

            cancelled = False

            execution_started: float | None = None

            try:

                await self._save(
                    job,
                    required=True,
                )

                async with self._sem:

                    job.status = "running"

                    job.started_at = utc_now()

                    queue_wait_ms = (
                        _datetime_duration_ms(
                            job.created_at,
                            job.started_at,
                        )
                    )

                    if queue_wait_ms is not None:

                        span.set_attribute(
                            "job.queue_wait_ms",
                            queue_wait_ms,
                        )

                    await self._save(
                        job,
                        required=True,
                        retry_transient=True,
                    )

                    # Execution timing begins only when
                    # the workflow is ready to run.
                    execution_started = (
                        time.perf_counter()
                    )

                    timeout_scope = asyncio.timeout(
                        self._timeout
                    )

                    try:

                        async with timeout_scope:

                            await self._runner(
                                state,
                                deps,
                            )

                    except TimeoutError:

                        # Distinguish workflow deadline
                        # exhaustion from an unrelated
                        # database or provider timeout.
                        if not timeout_scope.expired():
                            raise

                        state.fail(
                            "timeout"
                        )

                        job.status = "timed_out"

                        span.set_attribute(
                            "error.type",
                            "WorkflowTimeout",
                        )

                    else:

                        if timeout_scope.expired():

                            state.fail(
                                "timeout"
                            )

                            job.status = "timed_out"

                        elif state.status == "completed":

                            job.status = "completed"

                        else:

                            if state.status == "running":

                                state.fail(
                                    "incomplete_workflow"
                                )

                            job.status = "failed"

            except asyncio.CancelledError:

                state.fail(
                    "cancelled"
                )

                job.status = "failed"

                cancelled = True

                span.set_attribute(
                    "error.type",
                    "CancelledError",
                )

            except Exception as exc:

                error_type = type(exc).__name__

                logger.error(
                    "Workflow execution failed: "
                    "job_id=%s trace_id=%s error_type=%s",
                    job.job_id,
                    job.trace_id,
                    error_type,
                )

                state.record_error(
                    "runner",
                    error_type,
                )

                job.status = "failed"

                span.set_attribute(
                    "error.type",
                    error_type,
                )

            if execution_started is not None:

                execution_ms = _elapsed_ms(
                    execution_started
                )

                span.set_attribute(
                    "job.execution_ms",
                    execution_ms,
                )

                if job.status != "completed":

                    state.duration_ms = max(
                        state.duration_ms,
                        execution_ms,
                    )

            else:

                execution_ms = 0

            job.finished_at = utc_now()

            queue_wait_ms = _datetime_duration_ms(
                job.created_at,
                job.started_at,
            )

            total_duration_ms = (
                _datetime_duration_ms(
                    job.created_at,
                    job.finished_at,
                )
            )

            if total_duration_ms is not None:

                span.set_attribute(
                    "job.end_to_end_ms",
                    total_duration_ms,
                )

            span.set_attribute(
                "job.status",
                job.status,
            )

            if job.status == "completed":

                span.set_status(
                    Status(StatusCode.OK)
                )

            else:

                span.set_status(
                    Status(
                        StatusCode.ERROR,
                        job.status,
                    )
                )

            persistence_started = (
                time.perf_counter()
            )

            await self._persist_terminal(
                job,
                state,
            )

            persistence_ms = _elapsed_ms(
                persistence_started
            )

            span.set_attribute(
                "job.terminal_persistence_ms",
                persistence_ms,
            )

            logger.info(
                "Job completed: "
                "job_id=%s workflow=%s status=%s "
                "queue_wait_ms=%s execution_ms=%d "
                "end_to_end_ms=%s persistence_ms=%d "
                "llm_calls=%d tokens=%d trace_id=%s",
                job.job_id,
                job.workflow,
                job.status,
                queue_wait_ms,
                execution_ms,
                total_duration_ms,
                persistence_ms,
                state.total_llm_calls,
                state.total_tokens,
                job.trace_id,
            )

            if cancelled:

                raise asyncio.CancelledError()

            await self._notify(
                job
            )
