import logging
from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from app.human_review.release import ReleasedResult, released_view
from app.human_review.review_rules import priority_for
from app.orchestration.task_manager import Job
from app.schemas.review import Review, ReviewEvent
from app.utils.time_utils import utc_now

logger = logging.getLogger(__name__)

QUEUE_PAGE = 200  # the oldest pending reviews fetched per page: fine for an MVP queue


class ReviewStore(Protocol):
    async def create_if_absent(self, review_id: str, doc: dict) -> bool: ...
    async def get(self, review_id: str) -> dict | None: ...
    async def list_pending(self, limit: int) -> list[dict]: ...


class ReviewService:
    def __init__(self, store: ReviewStore, *, now: Callable[[], datetime] = utc_now) -> None:
        self._store = store
        self._now = now

    async def ensure_review(self, job: Job) -> Review | None:
        """Idempotent. Returns the review for a finished job that needs one (creating it if missing), else None."""
        state = job.result
        if state is None or not state.needs_human_review or job.status in ("queued", "running"):
            return None
        at = self._now()
        review = Review(
            review_id=job.job_id, job_id=job.job_id, workflow=job.workflow, document_id=job.document_id,
            priority=priority_for(state.review_codes), codes=list(state.review_codes),
            reasons=list(state.review_reasons), created_at=at,
            events=[ReviewEvent(at=at, actor="system", action="opened")],
        )
        created = await self._store.create_if_absent(review.review_id, review.model_dump(mode="json"))
        if created:
            logger.info("Review opened id=%s priority=%s codes=%s", review.review_id, review.priority, review.codes)
        doc = await self._store.get(review.review_id)
        return Review.model_validate(doc) if doc else review

    async def on_job_finished(self, job: Job) -> None:
        """Hook for the task manager."""
        await self.ensure_review(job)

    async def get(self, review_id: str) -> Review | None:
        doc = await self._store.get(review_id)
        return Review.model_validate(doc) if doc else None

    async def queue(self, limit: int = 50) -> list[Review]:
        """Pending reviews: high priority first, then oldest first."""
        reviews = [Review.model_validate(d) for d in await self._store.list_pending(QUEUE_PAGE)]
        reviews.sort(key=lambda r: (r.priority != "high", r.created_at))
        return reviews[:limit]

    async def view(self, job: Job, *, hold: bool | None = None) -> ReleasedResult:
        review = None
        try:
            review = await self.ensure_review(job)
        except Exception as exc:  # fail closed: released_view treats a missing record as pending
            logger.error("Review lookup failed: %s", type(exc).__name__)
        return released_view(job, review, hold=hold)

    async def delete_for_document(self, document_id: str) -> int:
        if not hasattr(self._store, "delete_by_document"):
            return 0
        return await self._store.delete_by_document(document_id)