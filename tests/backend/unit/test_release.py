import json

from review_fixture import SENTINEL, finished_job, review_for
from app.business_logic.escalation_rules import MESSAGES
from app.human_review.release import NOTICES, released_view


def test_running_jobs_show_progress_only():
    for status in ("queued", "running"):
        view = released_view(finished_job(status=status), None)
        assert (view.status, view.notice, view.summary, view.recommendations) == (
            "running", NOTICES["running"], None, [],
        )


def test_failed_and_timed_out_jobs_show_nothing():
    for status, step in (("failed", "contract"), ("timed_out", "timeout")):
        view = released_view(finished_job(status=status, failed_step=step), None)
        assert (view.status, view.notice) == ("failed", NOTICES["failed"])
        assert SENTINEL not in view.model_dump_json() and view.summary is None


def test_unflagged_job_is_released_untouched():
    view = released_view(finished_job(needs_review=False), None)
    assert (view.status, view.reviewed, view.notice) == ("released", False, None)
    assert view.summary.overview == SENTINEL and view.warnings == ["a warning"]
    assert [r.text for r in view.recommendations] == ["REC-TEXT"]


def test_pending_review_is_held_by_default():
    job = finished_job()
    view = released_view(job, review_for(job))
    assert (view.status, view.notice, view.summary, view.reviewed) == (
        "pending_review", NOTICES["pending_review"], None, False,
    )


def test_a_held_result_contains_no_job_content():
    job = finished_job()
    dumped = released_view(job, review_for(job)).model_dump_json()
    for secret in (SENTINEL, "REC-TEXT", "a warning", MESSAGES["verification_failed"]):
        assert secret not in dumped


def test_mandatory_review_cannot_be_disabled():
    job = finished_job()
    view = released_view(
        job, review_for(job), hold=False
    )

    assert view.status == "pending_review"
    assert view.notice == NOTICES["pending_review"]
    assert view.reviewed is False
    assert view.summary is None
    assert SENTINEL not in view.model_dump_json()


def test_a_missing_review_record_is_held():
    view = released_view(finished_job(), None)
    assert (view.status, view.summary) == ("pending_review", None)


def test_approved_result_is_released_with_the_note():
    job = finished_job()
    view = released_view(job, review_for(job, "approved", note="Checked against the contract."))
    assert (view.status, view.reviewed, view.reviewer_note) == ("released", True, "Checked against the contract.")
    assert view.summary.overview == SENTINEL and view.summary.overview_source == "model"


def test_rejected_result_shows_only_the_note():
    job = finished_job()
    view = released_view(job, review_for(job, "rejected", note="Figures do not match the contract."))
    assert (view.status, view.notice, view.reviewed) == ("rejected", NOTICES["rejected"], True)
    assert view.reviewer_note == "Figures do not match the contract."
    assert SENTINEL not in view.model_dump_json() and view.summary is None


def test_modified_report_replaces_the_overview():
    job = finished_job()
    view = released_view(job, review_for(job, "modified", replacement_text="Reviewer-approved contract overview.", note="Edited."))
    assert (view.status, view.reviewed, view.reviewer_note) == ("released", True, "Edited.")
    assert (view.summary.overview, view.summary.overview_source) == ("Reviewer-approved contract overview.", "reviewer")
    assert "Reviewer-approved contract overview." in view.summary.markdown and SENTINEL not in view.summary.markdown
    assert view.summary.disclaimer == "d"


def test_unsupported_modifications_remain_held():
    job = finished_job(workflow="legal_question")

    view = released_view(
        job,
        review_for(
            job,
            "modified",
            replacement_text="Reviewer-written legal answer.",
        ),
    )

    assert view.status == "pending_review"
    assert view.legal_answer is None
    assert SENTINEL not in view.model_dump_json()


def test_internal_rejection_reasons_are_not_shown():
    for workflow, field in (("legal_question", "legal_answer"), ("document_qa", "document_answer")):
        job = finished_job(workflow=workflow)
        view = released_view(job, review_for(job, "approved"))
        assert getattr(view, field).rejected_reason is None
        assert "internal reason" not in view.model_dump_json()
        assert job.result.model_dump()[field]["rejected_reason"] == "internal reason"  # the stored job keeps it


def test_the_view_is_json_safe():
    job = finished_job()
    for review in (None, review_for(job), review_for(job, "approved")):
        dumped = json.loads(released_view(job, review).model_dump_json())
        assert dumped["job_id"] == job.job_id