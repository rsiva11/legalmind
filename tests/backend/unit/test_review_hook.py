import asyncio

from review_fixture import SENTINEL, FakeReviewStore, summary
from test_task_manager import FakeStore, ok_runner
from app.business_logic.escalation_rules import MESSAGES
from app.human_review.review_service import ReviewService
from app.orchestration.orchestrator import Orchestrator
from app.orchestration.state import WorkflowRequest
from app.orchestration.task_manager import TaskManager

REQUEST = WorkflowRequest(document_id="d1", mode="full_analysis")


async def flagged_runner(state, deps=None):
    state.needs_human_review = True
    state.review_codes = ["verification_failed"]
    state.review_reasons = [MESSAGES["verification_failed"]]
    state.summary = summary()
    state.complete()


def make(runner=flagged_runner, hook=True):
    jobs, review_store = FakeStore(), FakeReviewStore()
    reviews = ReviewService(review_store)
    tasks = TaskManager(
        jobs, runner=runner, max_concurrent=1, timeout_seconds=5,
        on_finished=reviews.on_job_finished if hook else None,
    )
    return jobs, review_store, Orchestrator(tasks, reviews=reviews)


def test_a_flagged_job_opens_a_review_when_it_finishes():
    async def main():
        _, review_store, orch = make()
        sub = await orch.submit(REQUEST)
        await orch.wait_idle()
        return sub, review_store

    sub, review_store = asyncio.run(main())
    assert review_store.docs[sub.job_id]["status"] == "pending" and review_store.creates == 1


def test_the_user_view_of_a_flagged_job_is_held():
    async def main():
        _, _, orch = make()
        sub = await orch.submit(REQUEST)
        await orch.wait_idle()
        return await orch.get_result(sub.job_id)

    view = asyncio.run(main())
    assert (view.status, view.summary) == ("pending_review", None) and SENTINEL not in view.model_dump_json()


def test_an_unflagged_job_is_released_and_opens_no_review():
    async def main():
        _, review_store, orch = make(runner=ok_runner)
        sub = await orch.submit(REQUEST)
        await orch.wait_idle()
        return review_store, await orch.get_result(sub.job_id)

    review_store, view = asyncio.run(main())
    assert (view.status, view.reviewed, review_store.creates) == ("released", False, 0)


def test_the_hook_runs_after_the_job_is_saved():
    seen = []

    async def main():
        jobs = FakeStore()

        async def hook(job):
            seen.append((job.status, jobs.docs[job.job_id]["status"]))

        tasks = TaskManager(jobs, runner=ok_runner, max_concurrent=1, timeout_seconds=5, on_finished=hook)
        await Orchestrator(tasks).submit(REQUEST)
        await tasks.wait_all()

    asyncio.run(main())
    assert seen == [("completed", "completed")]


def test_a_failing_hook_does_not_fail_the_job():
    async def main():
        jobs = FakeStore()

        async def boom(job):
            raise RuntimeError("boom")

        tasks = TaskManager(jobs, runner=ok_runner, max_concurrent=1, timeout_seconds=5, on_finished=boom)
        sub = await Orchestrator(tasks).submit(REQUEST)
        await tasks.wait_all()
        return jobs.docs[sub.job_id]["status"]

    assert asyncio.run(main()) == "completed"


def test_the_hook_is_not_called_for_a_cancelled_job():
    calls = []

    async def main():
        started = asyncio.Event()

        async def forever(state, deps=None):
            started.set()
            await asyncio.sleep(60)

        async def hook(job):
            calls.append(job.job_id)

        tasks = TaskManager(FakeStore(), runner=forever, max_concurrent=1, timeout_seconds=100, on_finished=hook)
        await Orchestrator(tasks).submit(REQUEST)
        await started.wait()
        await tasks.shutdown()

    asyncio.run(main())
    assert calls == []


def test_without_a_review_service_a_flagged_result_is_still_held():
    async def main():
        jobs = FakeStore()
        tasks = TaskManager(jobs, runner=flagged_runner, max_concurrent=1, timeout_seconds=5)
        orch = Orchestrator(tasks)
        sub = await orch.submit(REQUEST)
        await orch.wait_idle()
        return await orch.get_result(sub.job_id)

    view = asyncio.run(main())
    assert (view.status, view.summary) == ("pending_review", None)


def test_unknown_job_has_no_result():
    async def main():
        _, _, orch = make()
        return await orch.get_result("nope")

    assert asyncio.run(main()) is None