import asyncio

from test_task_manager import FakeStore, ok_runner
from app.orchestration.orchestrator import Orchestrator
from app.orchestration.state import WorkflowRequest
from app.orchestration.task_manager import TaskManager

WARNING = "3 passage(s) of this document were withheld as suspicious when it was uploaded and are not used"


def run_submit(request, **kw):
    async def main():
        store = FakeStore()
        orchestrator = Orchestrator(TaskManager(store, runner=ok_runner, max_concurrent=1, timeout_seconds=5))
        submission = await orchestrator.submit(request, **kw)
        await orchestrator.wait_idle()
        return store.docs[submission.job_id]["result"]

    return asyncio.run(main())


def test_the_withheld_count_is_recorded_with_a_warning():
    result = run_submit(WorkflowRequest(document_id="d1", mode="full_analysis"), document_withheld_count=3)
    assert result["document_withheld_count"] == 3 and result["warnings"] == [WARNING]


def test_legal_questions_ignore_a_withheld_count():
    result = run_submit(WorkflowRequest(question="What is an NDA?"), document_withheld_count=3)
    assert result["document_withheld_count"] == 0 and result["warnings"] == []