
"""Background workflow execution and persistent trace correlation."""

from __future__ import annotations

import asyncio
import logging
import time

from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any, Literal, Protocol

from opentelemetry.trace import Status, StatusCode
from pydantic import BaseModel, Field

from app.config import get_settings
from app.observability.tracing import (
    get_current_trace_id,
    trace_async_span,
)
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


class TaskManager:

    def __init__(
        self,
        store: JobStore,
        *,
        runner: Any = run_workflow,
        max_concurrent: int | None = None,
        timeout_seconds: float | None = None,
        on_finished: Callable[
            [Job], Awaitable[None]
        ] | None = None,
    ) -> None:

        settings = get_settings()

        self._store = store
        self._runner = runner
        self._on_finished = on_finished

        self._sem = asyncio.Semaphore(
            max_concurrent
            or settings.max_concurrent_jobs
        )

        self._timeout = (
            timeout_seconds
            or settings.workflow_timeout_seconds
        )

        self._tasks: set[asyncio.Task] = set()

    async def submit(
        self,
        state: WorkflowState,
        deps: Any = None,
    ) -> str:
        """Persist a queued job before scheduling execution."""

        job = Job(
            job_id=state.request_id,
            workflow=state.workflow,
            document_id=state.document_id,
            initiator_id=state.initiator_id,
            created_at=utc_now(),
        )

        await self._save(
            job,
            required=True,
        )

        task = asyncio.create_task(
            self._run(job, state, deps),
            name=f"job-{job.job_id}",
        )

        self._tasks.add(task)

        task.add_done_callback(
            self._tasks.discard
        )

        return job.job_id

    async def get(
        self,
        job_id: str,
    ) -> Job | None:
        """Retrieve a persisted job."""

        doc = await self._store.get(job_id)

        return (
            Job.model_validate(doc)
            if doc
            else None
        )

    async def recover_orphans(self) -> int:
        """Mark interrupted jobs from previous runs as failed."""

        count = await self._store.fail_orphans(
            utc_now().isoformat()
        )

        if count:
            logger.warning(
                "Marked %d unfinished jobs "
                "from a previous run as failed",
                count,
            )

        return count

    async def wait_all(self) -> None:
        """Wait for all currently scheduled background jobs."""

        await asyncio.gather(
            *list(self._tasks),
            return_exceptions=True,
        )

    async def shutdown(self) -> None:
        """Cancel outstanding background jobs."""

        tasks = list(self._tasks)

        for task in tasks:
            task.cancel()

        await asyncio.gather(
            *tasks,
            return_exceptions=True,
        )

    async def _save(
        self,
        job: Job,
        *,
        required: bool = False,
    ) -> None:
        """Persist the job, including its trace correlation."""

        try:
            await self._store.save(
                job.job_id,
                job.model_dump(mode="json"),
            )

        except Exception as exc:

            if required:
                raise

            logger.error(
                "Could not save job %s: %s",
                job.job_id,
                type(exc).__name__,
            )

    async def _notify(
        self,
        job: Job,
    ) -> None:
        """Execute the existing post-workflow callback."""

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
                await self._on_finished(job)

        except Exception as exc:
            logger.error(
                "Job follow-up failed: %s",
                type(exc).__name__,
            )

    async def _run(
        self,
        job: Job,
        state: WorkflowState,
        deps: Any,
    ) -> None:
        """Execute a job inside a correlated telemetry span."""

        async with trace_async_span(
            "job.execute",
            attributes={
                "request.id": job.job_id,
                "workflow.name": job.workflow,
                "document.id": job.document_id,
            },
        ) as span:

            job.trace_id = get_current_trace_id()

            cancelled = False
            started = time.perf_counter()

            try:
                await self._save(job)

                async with self._sem:

                    job.status = "running"
                    job.started_at = utc_now()

                    await self._save(job)

                    try:
                        await asyncio.wait_for(
                            self._runner(state, deps),
                            self._timeout,
                        )

                    except TimeoutError:

                        state.fail("timeout")

                        state.duration_ms = int(
                            (
                                time.perf_counter()
                                - started
                            ) * 1000
                        )

                        job.status = "timed_out"

                        span.set_attribute(
                            "error.type",
                            "TimeoutError",
                        )

                    else:
                        job.status = (
                            "completed"
                            if state.status == "completed"
                            else "failed"
                        )

            except asyncio.CancelledError:

                state.fail("cancelled")
                job.status = "failed"
                cancelled = True

                span.set_attribute(
                    "error.type",
                    "CancelledError",
                )

            except Exception as exc:

                error_type = type(exc).__name__

                logger.error(
                    "Unexpected job runner failure "
                    "job=%s trace=%s type=%s",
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

            job.finished_at = utc_now()
            job.failed_step = state.failed_step
            job.result = state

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

            await self._save(job)

            logger.info(
                "Job %s finished status=%s trace_id=%s",
                job.job_id,
                job.status,
                job.trace_id,
            )

            if cancelled:
                raise asyncio.CancelledError()

            await self._notify(job)
