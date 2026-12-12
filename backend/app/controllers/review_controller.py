"""Human review request and response controller."""

from fastapi import HTTPException, Response

from app.core.security import Actor
from app.human_review.approval_service import (
    ApprovalService,
    Decision,
    DecisionError,
)
from app.human_review.escalation import (
    EscalationError,
    EscalationService,
)
from app.human_review.review_service import ReviewService
from app.orchestration.orchestrator import Orchestrator
from app.schemas.review import Review
from app.schemas.review_api import ReviewDetail
from app.services.audit_service import AuditService
from app.services.document_service import DocumentService
from app.services.review_application_service import (
    ReviewApplicationError,
    ReviewApplicationService,
)


_ERROR_STATUS = {
    "not_found": 404,
    "already_decided": 409,
    "already_senior": 409,
}


class ReviewController:
    """Coordinate restricted human review API responses."""

    def __init__(
        self,
        service: ReviewApplicationService,
    ) -> None:
        self._service = service

    @staticmethod
    def _protect_response(
        response: Response,
    ) -> None:
        """Prevent caching of restricted legal information."""

        response.headers["Cache-Control"] = "no-store"

    @staticmethod
    def _translate_error(
        exc: (
            ReviewApplicationError
            | DecisionError
            | EscalationError
        ),
    ) -> HTTPException:
        """Translate known application errors."""

        if isinstance(
            exc,
            ReviewApplicationError,
        ):
            status_code = exc.status

        else:
            status_code = _ERROR_STATUS.get(
                exc.code,
                422,
            )

        return HTTPException(
            status_code=status_code,
            detail=exc.message,
            headers={
                "Cache-Control": "no-store",
            },
        )

    async def queue(
        self,
        *,
        response: Response,
        actor: Actor,
        reviews: ReviewService,
        limit: int,
    ) -> list[Review]:
        """Return the restricted human review queue."""

        self._protect_response(response)

        try:
            return await self._service.queue(
                actor=actor,
                reviews=reviews,
                limit=limit,
            )

        except ReviewApplicationError as exc:
            raise self._translate_error(exc) from None

    async def list_overdue(
        self,
        *,
        response: Response,
        actor: Actor,
        escalations: EscalationService,
        limit: int,
    ) -> list[Review]:
        """Return overdue review records."""

        self._protect_response(response)

        try:
            return await self._service.list_overdue(
                actor=actor,
                escalations=escalations,
                limit=limit,
            )

        except (
            ReviewApplicationError,
            EscalationError,
        ) as exc:
            raise self._translate_error(exc) from None

    async def escalate_overdue(
        self,
        *,
        response: Response,
        actor: Actor,
        escalations: EscalationService,
    ) -> list[Review]:
        """Process overdue review escalations."""

        self._protect_response(response)

        try:
            return await self._service.escalate_overdue(
                actor=actor,
                escalations=escalations,
            )

        except (
            ReviewApplicationError,
            EscalationError,
        ) as exc:
            raise self._translate_error(exc) from None

    async def get_detail(
        self,
        *,
        response: Response,
        review_id: str,
        actor: Actor,
        reviews: ReviewService,
        orchestrator: Orchestrator,
        documents: DocumentService,
    ) -> ReviewDetail:
        """Return restricted review details."""

        self._protect_response(response)

        try:
            return await self._service.get_detail(
                review_id=review_id,
                actor=actor,
                reviews=reviews,
                orchestrator=orchestrator,
                documents=documents,
            )

        except ReviewApplicationError as exc:
            raise self._translate_error(exc) from None

    async def decide(
        self,
        *,
        response: Response,
        review_id: str,
        actor: Actor,
        decision: Decision,
        approvals: ApprovalService,
        reviews: ReviewService,
        orchestrator: Orchestrator,
        audit: AuditService | None = None,
    ) -> Review:
        """Return the result of a human review decision."""

        self._protect_response(response)

        try:
            return await self._service.decide(
                review_id=review_id,
                actor=actor,
                decision=decision,
                approvals=approvals,
                reviews=reviews,
                orchestrator=orchestrator,
                audit=audit,
            )

        except (
            ReviewApplicationError,
            DecisionError,
        ) as exc:
            raise self._translate_error(exc) from None

    async def escalate(
        self,
        *,
        response: Response,
        review_id: str,
        actor: Actor,
        code: str,
        escalations: EscalationService,
    ) -> Review:
        """Return an escalated review record."""

        self._protect_response(response)

        try:
            return await self._service.escalate(
                review_id=review_id,
                actor=actor,
                code=code,
                escalations=escalations,
            )

        except (
            ReviewApplicationError,
            EscalationError,
        ) as exc:
            raise self._translate_error(exc) from None