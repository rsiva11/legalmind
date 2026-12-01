import asyncio
from datetime import timedelta

import pytest

from review_fixture import T0, FakeReviewStore, finished_job
from app.human_review.approval_service import ApprovalService, Decision, DecisionError
from app.human_review.review_service import ReviewService
from app.schemas.review import Review


class RacyStore(FakeReviewStore):
    """Yields to the event loop on every read, so two deciders can both see 'pending'."""

    async def get(self, review_id):
        await asyncio.sleep(0)
        return await super().get(review_id)


def setup(workflow="full_analysis", store=None):
    store = store if store is not None else FakeReviewStore()
    job = finished_job(workflow=workflow)
    asyncio.run(ReviewService(store, now=lambda: T0).ensure_review(job))
    return store, job, ApprovalService(store, now=lambda: T0 + timedelta(minutes=5))


def decide(svc, job, reviewer="rev-1", **kw):
    return asyncio.run(svc.decide(job.job_id, reviewer, Decision(**kw)))


def refused(svc, job, **kw):
    with pytest.raises(DecisionError) as exc:
        decide(svc, job, **kw)
    return exc.value.code


def test_approve_records_the_decision():
    store, job, svc = setup()
    review = decide(svc, job, decision="approve", note="  Checked against the contract.  ")
    assert (review.status, review.reviewer_id, review.note, review.replacement_text) == (
        "approved", "rev-1", "Checked against the contract.", None,
    )
    assert review.decided_at == T0 + timedelta(minutes=5)
    assert [(e.actor, e.action) for e in review.events] == [("system", "opened"), ("rev-1", "approved")]
    assert Review.model_validate(store.docs[job.job_id]) == review


def test_reject_needs_a_real_note():
    store, job, svc = setup()
    for extra in ({}, {"note": None}, {"note": "short"}, {"note": "          "}):
        assert refused(svc, job, decision="reject", **extra) == "note_required"
    assert store.docs[job.job_id]["status"] == "pending"


def test_reject_with_a_note_is_recorded():
    _, job, svc = setup()
    review = decide(svc, job, decision="reject", note="Figures do not match the contract.")
    assert (review.status, review.note) == ("rejected", "Figures do not match the contract.")
    assert review.events[-1].action == "rejected"


def test_modify_needs_replacement_text():
    _, job, svc = setup()
    for extra in ({}, {"replacement_text": "too short"}, {"replacement_text": "   "}):
        assert refused(svc, job, decision="modify", **extra) == "replacement_required"


def test_modify_is_recorded_for_analysis_reports():
    _, job, svc = setup()
    text = "Reviewer-written overview of this analysis."
    review = decide(svc, job, decision="modify", replacement_text=text, note="Edited the overview.")
    assert (review.status, review.replacement_text, review.note) == ("modified", text, "Edited the overview.")
    assert review.events[-1].action == "modified"


def test_model_written_answers_cannot_be_modified():
    for workflow in ("legal_question", "document_qa"):
        _, job, svc = setup(workflow)
        assert refused(svc, job, decision="modify", replacement_text="x" * 30) == "not_allowed"
        assert decide(svc, job, decision="approve").status == "approved"


def test_replacement_text_only_goes_with_modify():
    _, job, svc = setup()
    assert refused(svc, job, decision="approve", replacement_text="x" * 30) == "unexpected_replacement"
    assert refused(svc, job, decision="reject", note="A proper reason here.", replacement_text="x" * 30) == (
        "unexpected_replacement"
    )


def test_a_decided_review_cannot_be_decided_again():
    store, job, svc = setup()
    decide(svc, job, decision="approve")
    assert refused(svc, job, decision="reject", note="Changed my mind about this.") == "already_decided"
    doc = store.docs[job.job_id]
    assert doc["status"] == "approved" and len(doc["events"]) == 2


def test_unknown_review():
    _, _, svc = setup()
    with pytest.raises(DecisionError) as exc:
        asyncio.run(svc.decide("0" * 32, "rev-1", Decision(decision="approve")))
    assert (exc.value.code, exc.value.message) == ("not_found", "Review not found")


def test_concurrent_decisions_only_one_wins():
    store, job, svc = setup(store=RacyStore())

    async def main():
        return await asyncio.gather(
            svc.decide(job.job_id, "rev-1", Decision(decision="approve")),
            svc.decide(job.job_id, "rev-2", Decision(decision="reject", note="Rejected by the second reviewer.")),
            return_exceptions=True,
        )

    results = asyncio.run(main())
    wins = [r for r in results if isinstance(r, Review)]
    losses = [r for r in results if isinstance(r, DecisionError)]
    assert len(wins) == 1 and len(losses) == 1 and losses[0].code == "already_decided"
    doc = store.docs[job.job_id]
    assert doc["status"] == wins[0].status and len(doc["events"]) == 2


def test_blank_notes_count_as_missing():
    _, job, svc = setup()
    assert decide(svc, job, decision="approve", note="   ").note is None


def test_decided_reviews_leave_the_queue():
    store, job, svc = setup()
    reviews = ReviewService(store, now=lambda: T0)
    assert [r.review_id for r in asyncio.run(reviews.queue())] == [job.job_id]
    decide(svc, job, decision="approve")
    assert asyncio.run(reviews.queue()) == []


def test_store_failure_is_raised():
    store, job, svc = setup()
    store.fail = True
    with pytest.raises(ConnectionError):
        decide(svc, job, decision="approve")