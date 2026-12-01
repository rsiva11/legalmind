import asyncio
from datetime import timedelta

import pytest

from review_fixture import SENTINEL, T0, FakeReviewStore, finished_job, review_for
from app.business_logic.escalation_rules import MESSAGES
from app.human_review.review_service import ReviewService
from app.schemas.review import Review


def service(store=None, times=None):
    store = store if store is not None else FakeReviewStore()
    clock = (lambda: T0) if times is None else (lambda it=iter(times): next(it))
    return store, ReviewService(store, now=clock)


def test_unflagged_job_gets_no_review():
    store, svc = service()
    assert asyncio.run(svc.ensure_review(finished_job(needs_review=False))) is None
    assert store.creates == 0


def test_a_running_job_gets_no_review():
    store, svc = service()
    assert asyncio.run(svc.ensure_review(finished_job(status="running"))) is None
    assert store.creates == 0


def test_flagged_job_opens_a_pending_review():
    store, svc = service()
    job = finished_job(codes=("verification_failed", "items_withheld"))
    review = asyncio.run(svc.ensure_review(job))
    assert (review.review_id, review.job_id, review.workflow, review.document_id) == (
        job.job_id, job.job_id, "full_analysis", "d1",
    )
    assert (review.status, review.priority, review.level) == ("pending", "high", "reviewer")
    assert review.codes == ["verification_failed", "items_withheld"]
    assert review.reasons == [MESSAGES["verification_failed"], MESSAGES["items_withheld"]]
    assert [(e.actor, e.action, e.code) for e in review.events] == [("system", "opened", None)]
    assert (review.created_at, review.reviewer_id, store.creates) == (T0, None, 1)


def test_opening_a_review_twice_changes_nothing():
    store, svc = service()
    job = finished_job()
    first = asyncio.run(svc.ensure_review(job))
    second = asyncio.run(svc.ensure_review(job))
    assert first == second and store.creates == 1 and len(store.docs) == 1


def test_a_job_stopped_by_a_guardrail_still_gets_a_review():
    store, svc = service()
    job = finished_job(status="failed", failed_step="guardrail:output", codes=("guardrail_failure",))
    review = asyncio.run(svc.ensure_review(job))
    assert (review.priority, review.codes, store.creates) == ("high", ["guardrail_failure"], 1)


def test_routine_findings_are_normal_priority():
    _, svc = service()
    review = asyncio.run(svc.ensure_review(finished_job(codes=("items_withheld",))))
    assert review.priority == "normal"


def test_stored_reviews_are_json_safe_and_round_trip():
    store, svc = service()
    review = asyncio.run(svc.ensure_review(finished_job()))
    assert Review.model_validate(store.docs[review.review_id]) == review
    assert asyncio.run(svc.get(review.review_id)) == review and asyncio.run(svc.get("nope")) is None


def test_queue_lists_pending_reviews_high_priority_first_then_oldest():
    times = [T0, T0 + timedelta(minutes=5), T0 + timedelta(minutes=10)]
    store, svc = service(times=times)
    normal = finished_job(codes=("items_withheld",))
    high_old = finished_job(codes=("verification_failed",))
    high_new = finished_job(codes=("guardrail_failure",))
    for job in (normal, high_old, high_new):
        asyncio.run(svc.ensure_review(job))
    done = finished_job()
    store.docs[done.job_id] = review_for(done, "approved").model_dump(mode="json")  # decided: not in the queue
    assert [r.review_id for r in asyncio.run(svc.queue())] == [high_old.job_id, high_new.job_id, normal.job_id]


def test_queue_respects_the_limit():
    _, svc = service()
    for _ in range(3):
        asyncio.run(svc.ensure_review(finished_job()))
    assert len(asyncio.run(svc.queue(limit=2))) == 2


def test_store_failure_is_raised_by_ensure_review():
    store, svc = service()
    store.fail = True
    with pytest.raises(ConnectionError):
        asyncio.run(svc.ensure_review(finished_job()))


def test_view_fails_closed_when_the_store_is_down():
    store, svc = service()
    store.fail = True
    view = asyncio.run(svc.view(finished_job()))
    assert (view.status, view.summary) == ("pending_review", None)
    assert SENTINEL not in view.model_dump_json()


def test_view_opens_a_missing_review_and_holds_the_result():
    store, svc = service()
    view = asyncio.run(svc.view(finished_job()))
    assert (view.status, store.creates) == ("pending_review", 1)


def test_view_releases_an_approved_review():
    store, svc = service()
    job = finished_job()
    store.docs[job.job_id] = review_for(job, "approved", note="OK.", reviewer_id="rev-1").model_dump(mode="json")
    view = asyncio.run(svc.view(job))
    assert (view.status, view.reviewed, view.reviewer_note, store.creates) == ("released", True, "OK.", 0)
    assert view.summary.overview == SENTINEL