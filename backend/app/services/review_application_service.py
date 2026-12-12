"""Application service for authorized human review workflows."""

from app.core.roles import ADMIN
from app.core.security import Actor
from app.human_review.approval_service import (
    ApprovalService,
    Decision,
)
from app.human_review.escalation import EscalationService
from app.human_review.review_rules import allowed_decisions
from app.human_review.review_service import ReviewService
from app.orchestration.orchestrator import Orchestrator
from app.orchestration.task_manager import Job
from app.schemas.review import Review
from app.schemas.review_api import (
    ReviewBrief,
    ReviewDetail,
)
from app.services.audit_service import AuditService
from app.services.document_service import (
    DocumentAccessError,
    DocumentService,
)


class ReviewApplicationError(Exception):
    """Safe human review application error."""

    def __init__(
        self,
        status: int,
        message: str,
    ) -> None:
        super().__init__(message)

        self.status = status
        self.message = message


class ReviewApplicationService:
    """Coordinate authorized human review operations."""

    @staticmethod
    def _require_admin(
        actor: Actor,
    ) -> None:
        """Enforce administrative access at the service boundary."""

        if actor.role != ADMIN:
            raise ReviewApplicationError(
                403,
                "Administrator access required",
            )

    @staticmethod
    async def _require_review(
        *,
        review_id: str,
        reviews: ReviewService,
    ) -> Review:
        """Retrieve an existing review."""

        review = await reviews.get(review_id)

        if review is None:
            raise ReviewApplicationError(
                404,
                "Review not found",
            )

        return review

    @staticmethod
    def _build_brief(
        job: Job | None,
        document_name: str | None,
    ) -> ReviewBrief:
        """Build a readable brief from stored analysis."""

        state = job.result if job else None

        if state is None:
            return ReviewBrief(
                document_name=document_name,
            )

        answer = (
            state.document_answer
            or state.legal_answer
        )

        key_facts: list[str] = []

        if state.summary is not None:
            for fact in state.summary.key_facts[:6]:
                text = (
                    fact
                    if isinstance(fact, str)
                    else fact.text
                )

                text = text.strip()

                if text:
                    key_facts.append(text)

        return ReviewBrief(
            document_name=document_name,
            overview=(
                state.summary.overview
                if state.summary
                else None
            ),
            key_facts=key_facts,
            risk_level=(
                state.risk.score.level
                if state.risk
                else None
            ),
            risk_points=(
                state.risk.score.total_points
                if state.risk
                else None
            ),
            compliance_counts=(
                dict(state.compliance.status_counts)
                if state.compliance
                else {}
            ),
            withheld_items=(
                list(state.verification.withheld_item_ids)
                if state.verification
                else []
            ),
            model_answer=(
                answer.answer
                if answer
                else None
            ),
        )

    @staticmethod
    def _validate_decision(
        *,
        review: Review,
        job: Job | None,
        actor: Actor,
        decision: Decision,
    ) -> None:
        """Validate analysis integrity and decision eligibility."""

        if (
            job is None
            or job.result is None
            or job.status != "completed"
            or job.result.status != "completed"
        ):
            raise ReviewApplicationError(
                409,
                "Analysis is not available for review",
            )

        if (
            review.review_id != job.job_id
            or review.job_id != job.job_id
            or review.workflow != job.workflow
            or review.document_id != job.document_id
        ):
            raise ReviewApplicationError(
                409,
                "Review identity mismatch",
            )

        owner_id = job.initiator_id

        result_owner_id = job.result.initiator_id

        if (
            owner_id
            and result_owner_id
            and owner_id != result_owner_id
        ):
            raise ReviewApplicationError(
                409,
                "Analysis ownership mismatch",
            )

        owner_id = owner_id or result_owner_id

        if not owner_id:
            raise ReviewApplicationError(
                409,
                "Analysis ownership cannot be verified",
            )

        if (
            actor.actor_id == owner_id
            and decision.decision in (
                "approve",
                "modify",
            )
        ):
            raise ReviewApplicationError(
                403,
                (
                    "Administrators cannot approve or modify "
                    "their own analysis"
                ),
            )

        if not job.result.needs_human_review:
            raise ReviewApplicationError(
                409,
                "Analysis does not require human review",
            )

    async def queue(
        self,
        *,
        actor: Actor,
        reviews: ReviewService,
        limit: int = 50,
    ) -> list[Review]:
        """Retrieve pending reviews by priority and age."""

        self._require_admin(actor)

        return await reviews.queue(limit)

    async def list_overdue(
        self,
        *,
        actor: Actor,
        escalations: EscalationService,
        limit: int = 50,
    ) -> list[Review]:
        """Retrieve pending reviews exceeding their SLA."""

        self._require_admin(actor)

        return await escalations.list_overdue(limit)

    async def escalate_overdue(
        self,
        *,
        actor: Actor,
        escalations: EscalationService,
    ) -> list[Review]:
        """Escalate reviews exceeding their SLA."""

        self._require_admin(actor)

        return await escalations.escalate_overdue(
            actor.actor_id,
        )

    async def get_detail(
        self,
        *,
        review_id: str,
        actor: Actor,
        reviews: ReviewService,
        orchestrator: Orchestrator,
        documents: DocumentService,
    ) -> ReviewDetail:
        """Retrieve restricted review and analysis details."""

        self._require_admin(actor)

        review = await self._require_review(
            review_id=review_id,
            reviews=reviews,
        )

        job = await orchestrator.get_job(
            review.job_id,
        )

        document_name = None

        if review.document_id:
            try:
                document = await documents.get(
                    review.document_id,
                    actor,
                )

                document_name = document.original_filename

            except DocumentAccessError:
                document_name = None

        return ReviewDetail(
            review=review,
            brief=self._build_brief(
                job,
                document_name,
            ),
            job=job,
            allowed_decisions=sorted(
                allowed_decisions(
                    review.workflow,
                ),
            ),
        )

    async def decide(
        self,
        *,
        review_id: str,
        actor: Actor,
        decision: Decision,
        approvals: ApprovalService,
        reviews: ReviewService,
        orchestrator: Orchestrator,
        audit: AuditService | None = None,
    ) -> Review:
        """Apply an authorized human review decision."""

        self._require_admin(actor)

        review = await self._require_review(
            review_id=review_id,
            reviews=reviews,
        )

        job = await orchestrator.get_job(
            review.job_id,
        )

        self._validate_decision(
            review=review,
            job=job,
            actor=actor,
            decision=decision,
        )

        result = await approvals.decide(
            review_id,
            actor.actor_id,
            decision,
        )

        if audit is not None:
            await audit.log_event(
                actor=actor,
                action="review_decided",
                resource_type="review",
                resource_id=review_id,
                metadata={
                    "decision": decision.decision,
                    "status": result.status,
                },
            )

        return result

    async def escalate(
        self,
        *,
        review_id: str,
        actor: Actor,
        code: str,
        escalations: EscalationService,
    ) -> Review:
        """Escalate an authorized pending review."""

        self._require_admin(actor)

        return await escalations.escalate(
            review_id,
            actor.actor_id,
            code=code,
        )