import json
from datetime import datetime, timezone

from app.agents.document_qa.schemas import DocumentAnswer
from app.agents.legal_assistant.schemas import LegalAnswer
from app.agents.summary.schemas import SummaryReport
from app.business_logic.escalation_rules import MESSAGES
from app.business_logic.recommendation_engine import Recommendation
from app.orchestration.router import route
from app.orchestration.state import WorkflowRequest, WorkflowState
from app.orchestration.task_manager import Job
from app.schemas.review import Review, ReviewEvent
from app.utils.time_utils import utc_now

SENTINEL = "SENSITIVE-OVERVIEW"
T0 = datetime(2026, 11, 25, 10, 0, tzinfo=timezone.utc)


class FakeReviewStore:
    """In-memory review store. Proves every stored document is JSON-safe."""

    def __init__(self):
        self.docs, self.creates, self.fail = {}, 0, False

    async def create_if_absent(self, review_id, doc):
        if self.fail:
            raise ConnectionError("store down")
        if review_id in self.docs:
            return False
        self.docs[review_id] = json.loads(json.dumps(doc))
        self.creates += 1
        return True

    async def get(self, review_id):
        if self.fail:
            raise ConnectionError("store down")
        doc = self.docs.get(review_id)
        return json.loads(json.dumps(doc)) if doc else None

    async def list_pending(self, limit):
        docs = [json.loads(json.dumps(d)) for d in self.docs.values() if d["status"] == "pending"]
        docs.sort(key=lambda d: d["created_at"])
        return docs[:limit]

    async def decide_if_pending(self, review_id, fields, event):
        if self.fail:
            raise ConnectionError("store down")
        doc = self.docs.get(review_id)
        if doc is None or doc["status"] != "pending":
            return False
        doc.update(json.loads(json.dumps(fields)))
        doc["events"].append(json.loads(json.dumps(event)))
        return True


def summary(overview=SENTINEL) -> SummaryReport:
    return SummaryReport(
        document_id="d1", status="ok", verification_result="pass", overview=overview, overview_source="model",
        key_facts=[], compliance=[], risk=None, suggestions=[], could_not_confirm=[], disclaimer="d",
        markdown=f"## Overview\n{overview}",
    )


def finished_job(*, workflow="full_analysis", status="completed", needs_review=True,
                 codes=("verification_failed",), failed_step=None, overview=SENTINEL) -> Job:
    if workflow == "full_analysis":
        req = WorkflowRequest(document_id="d1", mode="full_analysis")
    elif workflow == "document_qa":
        req = WorkflowRequest(document_id="d1", question="What is the notice period?", mode="document_qa")
    else:
        req = WorkflowRequest(question="What is a notice period?")
    state = WorkflowState.start(req, route(req))
    base = dict(job_id=state.request_id, workflow=workflow, document_id=state.document_id, status=status,
                created_at=utc_now())
    if status in ("queued", "running"):
        return Job(**base)

    state.needs_human_review = needs_review
    state.review_codes = list(codes) if needs_review else []
    state.review_reasons = [MESSAGES[c] for c in state.review_codes]
    state.warnings = ["a warning"]
    if workflow == "full_analysis":
        state.summary = summary(overview)
        state.recommendations = [Recommendation(code="verification_failed", text="REC-TEXT", source="review")]
    elif workflow == "legal_question":
        state.legal_answer = LegalAnswer(answer=overview, disclaimer="d", rejected_reason="internal reason")
    else:
        state.document_answer = DocumentAnswer(
            document_id="d1", status="unverified", answer=overview, citations=[], rejected_reason="internal reason",
            evidence_labels=[], context_truncated=False,
        )
    if status == "completed":
        state.complete()
    else:
        state.fail(failed_step or "contract")
    return Job(**base, result=state, failed_step=state.failed_step)


def review_for(job: Job, status="pending", **kw) -> Review:
    base = dict(
        review_id=job.job_id, job_id=job.job_id, workflow=job.workflow, document_id=job.document_id,
        status=status, priority="high", codes=list(job.result.review_codes),
        reasons=list(job.result.review_reasons), created_at=T0,
        events=[ReviewEvent(at=T0, actor="system", action="opened")],
    )
    if status != "pending":
        base.update(
            reviewer_id="rev-1",
            decided_at=T0,
        )
    base.update(kw)
    return Review(**base)