
"""Background workflow execution with atomic job admission."""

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


class TaskManager:
    """Schedule workflows and persist their lifecycle."""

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

        self._store = store

        self._runner = runner

        self._on_finished = on_finished

        concurrency = (
            settings.max_concurrent_jobs
            if max_concurrent is None
            else max_concurrent
        )

        if concurrency <= 0:

            raise ValueError(
                "Maximum concurrent jobs must be positive"
            )

        self._sem = asyncio.Semaphore(
            concurrency
        )

        self._timeout = (
            settings.workflow_timeout_seconds
            if timeout_seconds is None
            else timeout_seconds
        )

        if self._timeout <= 0:

            raise ValueError(
                "Workflow timeout must be positive"
            )

        self._tasks: set[asyncio.Task] = set()

        self._closing = False

    async def submit(
        self,
        state: WorkflowState,
        deps: Any = None,
        *,
        active_dedupe_key: str | None = None,
    ) -> str:
        """Atomically admit and schedule a workflow."""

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
                    "Duplicate active analysis reused: "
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

        if self._closing:

            job.status = "failed"

            job.failed_step = "server_shutdown"

            job.finished_at = utc_now()

            job.active_dedupe_key = None

            await self._save(
                job,
                required=True,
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

    def _on_task_done(
        self,
        task: asyncio.Task,
    ) -> None:
        """Remove completed tasks and observe exceptions."""

        self._tasks.discard(
            task
        )

        if task.cancelled():
            return

        error = task.exception()

        if error is not None:

            logger.error(
                "Unhandled workflow task failure: "
                "error_type=%s",
                type(error).__name__,
            )

    async def get(
        self,
        job_id: str,
    ) -> Job | None:

        doc = await self._store.get(
            job_id
        )

        return (
            Job.model_validate(doc)
            if doc is not None
            else None
        )

    async def recover_orphans(
        self,
    ) -> int:
        """Recover interrupted jobs after application restart."""

        count = await self._store.fail_orphans(
            utc_now().isoformat()
        )

        if count:

            logger.warning(
                "Recovered %d interrupted jobs",
                count,
            )

        return count

    async def wait_all(
        self,
    ) -> None:

        while self._tasks:

            await asyncio.gather(
                *list(self._tasks),
                return_exceptions=True,
            )

    async def shutdown(
        self,
    ) -> None:
        """Stop accepting work and cancel outstanding tasks."""

        self._closing = True

        tasks = list(
            self._tasks
        )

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

        try:

            await self._store.save(
                job.job_id,
                job.model_dump(mode="json"),
            )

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

    async def _notify(
        self,
        job: Job,
    ) -> None:
        """Run existing post-workflow review processing."""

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

        except Exception as exc:

            logger.error(
                "Job follow-up failed: "
                "job_id=%s error_type=%s",
                job.job_id,
                type(exc).__name__,
            )

    async def _run(
        self,
        job: Job,
        state: WorkflowState,
        deps: Any,
    ) -> None:
        """Execute a workflow within its persisted lifecycle."""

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

            started = time.perf_counter()

            try:

                await self._save(job)

                async with self._sem:

                    job.status = "running"

                    job.started_at = utc_now()

                    # Do not execute expensive inference
                    # if the running state cannot persist.
                    await self._save(
                        job,
                        required=True,
                    )

                    try:

                        await asyncio.wait_for(
                            self._runner(
                                state,
                                deps,
                            ),
                            timeout=self._timeout,
                        )

                    except TimeoutError:

                        state.fail(
                            "timeout"
                        )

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

                error_type = type(
                    exc
                ).__name__

                logger.error(
                    "Unexpected workflow failure: "
                    "job_id=%s trace_id=%s "
                    "error_type=%s",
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

            job.failed_step = (
                state.failed_step
            )

            job.result = state

            # Terminal persistence releases the active
            # MongoDB uniqueness constraint.
            job.active_dedupe_key = None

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

            # Review processing must not run against
            # a result that failed to persist.
            await self._save(
                job,
                required=True,
            )

            logger.info(
                "Job finished: "
                "job_id=%s status=%s trace_id=%s",
                job.job_id,
                job.status,
                job.trace_id,
            )

            if cancelled:

                raise asyncio.CancelledError()

            await self._notify(
                job
            )
