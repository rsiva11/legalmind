
import asyncio

import pytest

from api_fixture import (
    ANSWER,
    REVIEWER,
    flagged_legal_runner,
    make_api,
    submit,
    wait_result,
)
from test_task_manager import FakeStore

from app.config import get_settings
from app.core.security import Actor, create_access_token
from app.orchestration.orchestrator import Orchestrator
from app.orchestration.router import route
from app.orchestration.state import WorkflowRequest, WorkflowState
from app.orchestration.task_manager import Job, TaskManager
from app.utils.time_utils import utc_now


QUESTION = {"question": "What is a notice period?"}


def bearer(actor_id: str, role="user"):
    token = create_access_token(actor_id, role)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def jwt_config(monkeypatch):
    monkeypatch.setattr(
        get_settings(),
        "jwt_secret_key",
        "synthetic-test-secret-for-job-authorization-0123456789",
    )


def make_job(
    *,
    owner="alice",
    workflow="legal_question",
    status="completed",
    result_owner=None,
    include_result=True,
):
    request = WorkflowRequest(
        question="What is a notice period?",
        mode=workflow,
        document_id=(
            None
            if workflow == "legal_question"
            else "document-1"
        ),
    )

    state = WorkflowState.start(
        request,
        route(request),
        initiator_id=result_owner,
    )

    state.complete()

    return Job(
        job_id=state.request_id,
        workflow=state.workflow,
        document_id=state.document_id,
        initiator_id=owner,
        status=status,
        created_at=utc_now(),
        result=state if include_result else None,
    )


@pytest.mark.parametrize(
    "status",
    ["queued", "running", "completed", "failed", "timed_out"],
)
def test_owner_access_across_job_lifecycle(status):
    job = make_job(
        status=status,
        include_result=status not in ("queued", "running"),
    )

    owner = Actor(actor_id="alice", role="user")
    stranger = Actor(actor_id="bob", role="user")

    assert Orchestrator.can_access_job(job, owner)
    assert not Orchestrator.can_access_job(job, stranger)


@pytest.mark.parametrize(
    "workflow",
    ["document_qa", "full_analysis"],
)
def test_reviewer_can_access_document_jobs(workflow):
    job = make_job(workflow=workflow)
    reviewer = Actor(actor_id="reviewer-1", role="reviewer")

    assert Orchestrator.can_access_job(job, reviewer)


def test_reviewer_cannot_access_unrelated_legal_question():
    job = make_job()
    reviewer = Actor(actor_id="reviewer-1", role="reviewer")

    assert not Orchestrator.can_access_job(job, reviewer)


def test_reviewer_can_access_own_legal_question():
    job = make_job(owner="reviewer-1")
    reviewer = Actor(actor_id="reviewer-1", role="reviewer")

    assert Orchestrator.can_access_job(job, reviewer)


def test_legacy_job_with_known_owner():
    job = make_job(owner=None, result_owner="alice")

    assert Orchestrator.can_access_job(
        job,
        Actor(actor_id="alice", role="user"),
    )

    assert not Orchestrator.can_access_job(
        job,
        Actor(actor_id="bob", role="user"),
    )


@pytest.mark.parametrize("role", ["user", "reviewer", "senior"])
def test_unknown_ownership_fails_closed(role):
    job = make_job(
        owner=None,
        result_owner=None,
        workflow="full_analysis",
    )

    assert not Orchestrator.can_access_job(
        job,
        Actor(actor_id="alice", role=role),
    )


def test_conflicting_ownership_fails_closed():
    job = make_job(
        owner="alice",
        result_owner="bob",
    )

    for actor_id in ("alice", "bob"):
        assert not Orchestrator.can_access_job(
            job,
            Actor(actor_id=actor_id, role="user"),
        )


def test_owner_is_persisted_before_execution():
    async def main():
        store = FakeStore()
        started = asyncio.Event()
        finish = asyncio.Event()

        async def runner(state, deps=None):
            started.set()
            await finish.wait()
            state.complete()

        manager = TaskManager(
            store,
            runner=runner,
            max_concurrent=1,
            timeout_seconds=5,
        )

        request = WorkflowRequest(**QUESTION)

        state = WorkflowState.start(
            request,
            route(request),
            initiator_id="alice",
        )

        try:
            job_id = await manager.submit(state)

            queued = store.docs[job_id]

            assert queued["status"] == "queued"
            assert queued["initiator_id"] == "alice"
            assert queued["result"] is None

            await asyncio.wait_for(started.wait(), timeout=2)

            running = await manager.get(job_id)

            assert running.status == "running"
            assert running.initiator_id == "alice"
            assert running.result is None

            finish.set()
            await manager.wait_all()

            completed = await manager.get(job_id)

            assert completed.status == "completed"
            assert completed.initiator_id == "alice"
            assert completed.result.initiator_id == "alice"

        finally:
            finish.set()
            await manager.shutdown()

    asyncio.run(main())


def test_api_prevents_cross_user_access(monkeypatch, jwt_config):
    with make_api(monkeypatch) as api:
        alice = bearer("alice")
        bob = bearer("bob")

        response = submit(api, QUESTION, headers=alice)
        assert response.status_code == 202

        job_id = response.json()["job_id"]
        url = f"/api/v1/analysis/jobs/{job_id}"

        owner_result = wait_result(api, job_id, headers=alice)

        assert owner_result.status_code == 200
        assert owner_result.json()["status"] == "released"
        assert owner_result.json()["legal_answer"]["answer"] == ANSWER

        denied = api.client.get(url, headers=bob)

        assert denied.status_code == 404
        assert denied.json() == {"detail": "Job not found"}
        assert denied.headers["cache-control"] == "no-store"
        assert ANSWER not in denied.text

        assert api.client.get(url).status_code == 401

        assert "initiator_id" not in owner_result.json()


def test_api_reviewer_cannot_read_private_question(
    monkeypatch,
    jwt_config,
):
    with make_api(monkeypatch) as api:
        alice = bearer("alice")
        reviewer = bearer("reviewer-1", "reviewer")

        response = submit(api, QUESTION, headers=alice)
        assert response.status_code == 202

        job_id = response.json()["job_id"]
        wait_result(api, job_id, headers=alice)

        denied = api.client.get(
            f"/api/v1/analysis/jobs/{job_id}",
            headers=reviewer,
        )

        assert denied.status_code == 404
        assert ANSWER not in denied.text


def test_authorization_preserves_review_hold(
    monkeypatch,
    jwt_config,
):
    with make_api(
        monkeypatch,
        runner=flagged_legal_runner,
    ) as api:
        alice = bearer("alice")
        bob = bearer("bob")

        response = submit(api, QUESTION, headers=alice)
        assert response.status_code == 202

        job_id = response.json()["job_id"]
        url = f"/api/v1/analysis/jobs/{job_id}"

        held = wait_result(api, job_id, headers=alice)

        assert held.status_code == 200
        assert held.json()["status"] == "pending_review"
        assert held.json()["legal_answer"] is None
        assert ANSWER not in held.text

        assert api.client.get(url, headers=bob).status_code == 404

        approval = api.client.post(
            f"/api/v1/review/{job_id}/decision",
            json={"decision": "approve", "note": "Checked."},
            headers=REVIEWER,
        )

        assert approval.status_code == 200

        released = api.client.get(url, headers=alice)

        assert released.status_code == 200
        assert released.json()["status"] == "released"
        assert released.json()["legal_answer"]["answer"] == ANSWER

        assert api.client.get(url, headers=bob).status_code == 404
