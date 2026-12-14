
"""Workflow orchestration and authorized job admission."""

from __future__ import annotations

import logging

from typing import Any

from pydantic import BaseModel, Field

from app.core.roles import VALID_ROLES
from app.core.security import Actor
from app.database.repositories.contract_repository import MongoDocumentStore
from app.database.repositories.job_repository import (
    MongoJobStore,
)
from app.database.repositories.review_repository import (
    MongoReviewStore,
)
from app.guardrails.guardrail_manager import (
    GuardrailManager,
)
from app.guardrails.input_guardrail import (
    GUARDRAIL_ERROR_MESSAGE,
    InputCheck,
)
from app.guardrails.result import (
    GuardrailBlocked,
    GuardrailFinding,
)
from app.human_review.release import (
    ReleasedResult,
    released_view,
)
from app.human_review.review_service import (
    ReviewService,
)
from app.orchestration.router import route
from app.orchestration.state import (
    Workflow,
    WorkflowRequest,
    WorkflowState,
)
from app.orchestration.task_manager import (
    Job,
    TaskManager,
)
from app.orchestration.workflow import WorkflowDeps


logger = logging.getLogger(__name__)


PII_NOTICE = (
    "Personal identifiers in your question were masked "
    "in the stored copy. The original text is still sent "
    "to the language model to answer you."
)


class Submission(BaseModel):

    job_id: str

    workflow: Workflow

    reason: str

    notices: list[str] = Field(
        default_factory=list
    )


class Orchestrator:
    """Coordinate guarded and authorized legal workflows."""

    def __init__(
        self,
        tasks: TaskManager,
        guardrails: Any = None,
        reviews: ReviewService | None = None,
        workflow_deps: WorkflowDeps | None = None,
        document_store: MongoDocumentStore | None = None,
    ) -> None:

        self._tasks = tasks

        self._guardrails = (
            guardrails
            if guardrails is not None
            else GuardrailManager()
        )

        self._reviews = reviews

        self._workflow_deps = workflow_deps
        self._document_store = (
            document_store if document_store is not None else MongoDocumentStore()
        )

    def _check_input(
        self,
        request: WorkflowRequest,
    ) -> InputCheck:
        """Validate input before any job admission or reuse."""

        try:

            check = self._guardrails.check_input(
                request.question,
                request.document_id,
            )

        except Exception as exc:

            logger.error(
                "Input guardrail raised %s",
                type(exc).__name__,
            )

            raise GuardrailBlocked(
                GUARDRAIL_ERROR_MESSAGE,
                [
                    GuardrailFinding(
                        guardrail="input",
                        action="block",
                        code="guardrail_error",
                        field="request",
                        detail=(
                            "The input check failed, "
                            "so the request was blocked"
                        ),
                    ),
                ],
            ) from exc

        if check.action == "block":

            blocked = sorted({
                finding.code
                for finding in check.result.findings
                if finding.action == "block"
            })

            logger.warning(
                "Request blocked by input guardrail: %s",
                blocked,
            )

            raise GuardrailBlocked(
                check.user_message
                or GUARDRAIL_ERROR_MESSAGE,
                check.result.findings,
            )

        return check

    async def submit(
        self,
        request: WorkflowRequest,
        deps: Any = None,
        *,
        document_withheld_count: int = 0,
        initiator_id: str | None = None,
        active_dedupe_key: str | None = None,
    ) -> Submission:
        """Validate, route and admit an analysis workflow."""

        check = self._check_input(
            request
        )

        decision = route(
            request
        )

        state = WorkflowState.start(
            request,
            decision,
            initiator_id=initiator_id,
        )

        state.question_masked = (
            check.masked_question
        )

        state.guardrail_findings.extend(
            check.result.findings
        )

        if (
            document_withheld_count > 0
            and decision.workflow != "legal_question"
        ):

            state.document_withheld_count = (
                document_withheld_count
            )

            state.warnings.append(
                f"{document_withheld_count} passage(s) "
                "of this document were withheld as "
                "suspicious when it was uploaded "
                "and are not used"
            )

        resolved_deps = (
            deps
            if deps is not None
            else self._workflow_deps
        )

        # Only the normal authenticated full-analysis
        # workflow may participate in deduplication.
        # Custom execution dependencies are excluded.
        use_deduplication = (
            active_dedupe_key is not None
            and decision.workflow == "full_analysis"
            and state.document_id is not None
            and initiator_id is not None
            and deps is None
        )

        if use_deduplication:

            job_id = await self._tasks.submit(
                state,
                resolved_deps,
                active_dedupe_key=active_dedupe_key,
            )

        else:

            job_id = await self._tasks.submit(
                state,
                resolved_deps,
            )

        notices = []

        if any(
            finding.code == "pii_masked"
            for finding in check.result.findings
        ):

            notices.append(
                PII_NOTICE
            )

        reused = (
            job_id != state.request_id
        )

        if reused:

            notices.append(
                "An equivalent document analysis is "
                "already being processed. The existing "
                "analysis job will be used."
            )

        return Submission(
            job_id=job_id,
            workflow=decision.workflow,
            reason=(
                "Existing active document analysis"
                if reused
                else decision.reason
            ),
            notices=notices,
        )

    async def get_job(
        self,
        job_id: str,
    ) -> Job | None:
        """Retrieve an internal workflow job."""

        return await self._tasks.get(
            job_id
        )

    @staticmethod
    def can_access_job(
        job: Job,
        actor: Actor,
    ) -> bool:
        """Authorize access using persisted ownership."""

        if actor.role not in VALID_ROLES:

            return False

        owner_id = job.initiator_id

        result_owner_id = (
            job.result.initiator_id
            if job.result is not None
            else None
        )

        # Conflicting ownership is always rejected.
        if (
            owner_id
            and result_owner_id
            and owner_id != result_owner_id
        ):

            return False

        owner_id = (
            owner_id
            or result_owner_id
        )

        if not owner_id:

            return False

        # Administrative review has its own dedicated service and routes.
        # Personal job access never grants a role-based ownership bypass.
        return actor.actor_id == owner_id

    async def get_authorized_job(
        self,
        job_id: str,
        actor: Actor,
    ) -> Job | None:
        """Return a job only when access is authorized."""

        job = await self.get_job(
            job_id
        )

        if (
            job is None
            or not self.can_access_job(
                job,
                actor,
            )
        ):

            return None

        # Older jobs may have been created through the former administrator
        # bypass. Recheck the current document owner before releasing content.
        if job.document_id:
            document = await self._document_store.get(job.document_id)
            if document is None or document.get("owner_id") != actor.actor_id:
                return None

        return job

    async def get_authorized_result(
        self,
        job_id: str,
        actor: Actor,
    ) -> ReleasedResult | None:
        """Apply ownership and mandatory release controls."""

        job = await self.get_authorized_job(
            job_id,
            actor,
        )

        if job is None:

            return None

        if self._reviews is None:

            return released_view(
                job,
                None,
            )

        return await self._reviews.view(
            job
        )

    async def get_result(
        self,
        job_id: str,
    ) -> ReleasedResult | None:
        """Internal release-controlled result retrieval."""

        job = await self._tasks.get(
            job_id
        )

        if job is None:

            return None

        if self._reviews is None:

            return released_view(
                job,
                None,
            )

        return await self._reviews.view(
            job
        )

    async def startup(
        self,
    ) -> int:

        return await self._tasks.recover_orphans()

    async def wait_idle(
        self,
    ) -> None:

        await self._tasks.wait_all()

    async def shutdown(
        self,
    ) -> None:

        await self._tasks.shutdown()


def build_orchestrator() -> Orchestrator:
    """Construct the existing standalone orchestrator."""

    reviews = ReviewService(
        MongoReviewStore()
    )

    tasks = TaskManager(
        MongoJobStore(),
        on_finished=reviews.on_job_finished,
    )

    return Orchestrator(
        tasks,
        reviews=reviews,
    )
