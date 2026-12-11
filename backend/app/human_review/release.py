from typing import Literal

from pydantic import BaseModel

from app.agents.document_qa.schemas import DocumentAnswer
from app.agents.legal_assistant.schemas import LegalAnswer
from app.agents.summary.agent import render_markdown
from app.agents.summary.schemas import SummaryReport
from app.business_logic.recommendation_engine import Recommendation
from app.config import get_settings
from app.llm.model_config import calculate_cost_usd
from app.orchestration.task_manager import Job
from app.schemas.review import Review

NOTICES = {
    "running": "Your request is still being processed.",
    "failed": "The request could not be completed.",
    "pending_review": "This result is waiting for human review before it can be shown.",
    "rejected": "A reviewer did not approve this result, so it cannot be shown.",
    "flagged": "This result was flagged for review and has not been reviewed yet.",
}


class AgentTraceStep(BaseModel):
    agent: str
    status: Literal["ok", "failed"]
    duration_ms: int
    llm_calls: int
    tokens: int
    error_type: str | None = None


class VerificationSummary(BaseModel):
    result: str
    semantic_checked: bool
    counts: dict[str, int] = {}
    withheld_count: int = 0
    issue_codes: list[str] = []


class StatutoryRef(BaseModel):
    source_title: str
    page_number: int | None = None
    source_url: str | None = None


class OrchestrationSummary(BaseModel):
    duration_ms: int
    total_llm_calls: int
    total_tokens: int
    estimated_cost_usd: float
    steps: list[AgentTraceStep] = []
    verification: VerificationSummary | None = None
    legal_references: list[StatutoryRef] = []
    guardrail_blocks: int = 0
    guardrail_flags: int = 0
    needs_human_review: bool = False
    review_codes: list[str] = []
    review_reasons: list[str] = []


class ReleasedResult(BaseModel):
    """The only shape the API may return to a user. Internal fields never appear here."""

    job_id: str
    workflow: str
    status: Literal["running", "failed", "pending_review", "rejected", "released"]
    notice: str | None = None
    reviewed: bool = False
    reviewer_note: str | None = None
    legal_answer: LegalAnswer | None = None
    document_answer: DocumentAnswer | None = None
    summary: SummaryReport | None = None
    recommendations: list[Recommendation] = []
    warnings: list[str] = []
    orchestration: OrchestrationSummary | None = None


def _public(answer):
    """rejected_reason is for reviewers and logs, not end users."""
    return answer.model_copy(update={"rejected_reason": None}) if answer is not None else None


def _build_orchestration(state) -> OrchestrationSummary:
    model_name = get_settings().groq_model
    est_prompt = int(state.total_tokens * 0.75)
    est_completion = max(0, state.total_tokens - est_prompt)
    est_cost = calculate_cost_usd(model_name, est_prompt, est_completion)

    verification = None
    if state.verification is not None:
        v = state.verification
        verification = VerificationSummary(
            result=v.result,
            semantic_checked=v.semantic_checked,
            counts=dict(v.counts),
            withheld_count=len(v.withheld_item_ids),
            issue_codes=[i.code for i in v.issues],
        )

    refs: list[StatutoryRef] = []
    if state.research is not None and state.research.passages:
        seen = set()
        for p in state.research.passages:
            key = (p.source_title, p.page_number)
            if key not in seen:
                seen.add(key)
                refs.append(
                    StatutoryRef(
                        source_title=p.source_title,
                        page_number=p.page_number,
                        source_url=p.source_url,
                    )
                )

    blocks = sum(1 for f in state.guardrail_findings if f.action == "block")
    flags = sum(1 for f in state.guardrail_findings if f.action == "flag")

    return OrchestrationSummary(
        duration_ms=state.duration_ms,
        total_llm_calls=state.total_llm_calls,
        total_tokens=state.total_tokens,
        estimated_cost_usd=est_cost,
        steps=[
            AgentTraceStep(
                agent=s.agent,
                status=s.status,
                duration_ms=s.duration_ms,
                llm_calls=s.llm_calls,
                tokens=s.tokens,
                error_type=s.error_type,
            )
            for s in state.steps
        ],
        verification=verification,
        legal_references=refs,
        guardrail_blocks=blocks,
        guardrail_flags=flags,
        needs_human_review=state.needs_human_review,
        review_codes=list(state.review_codes),
        review_reasons=list(state.review_reasons),
    )


def released_view(
    job: Job,
    review: Review | None,
    *,
    hold: bool | None = None,
) -> ReleasedResult:
    """Release completed results only after required human approval.

    The hold argument remains for backward compatibility.
    It cannot bypass mandatory review.
    """

    base = {
        "job_id": job.job_id,
        "workflow": job.workflow,
    }

    if job.status in ("queued", "running"):
        return ReleasedResult(
            status="running",
            notice=NOTICES["running"],
            **base,
        )

    state = job.result

    if (
        job.status != "completed"
        or state is None
        or state.status != "completed"
    ):
        return ReleasedResult(
            status="failed",
            notice=NOTICES["failed"],
            **base,
        )

    if review is not None:
        if (
            review.review_id != job.job_id
            or review.job_id != job.job_id
            or review.workflow != job.workflow
            or review.document_id != job.document_id
        ):
            review = None

    requires_review = (
        state.needs_human_review
        or review is not None
    )

    if requires_review:
        if review is None or review.status == "pending":
            return ReleasedResult(
                status="pending_review",
                notice=NOTICES["pending_review"],
                **base,
            )

        if review.status == "rejected":
            return ReleasedResult(
                status="rejected",
                notice=NOTICES["rejected"],
                reviewed=True,
                reviewer_note=review.note,
                **base,
            )

        if (
            review.status not in ("approved", "modified")
            or not review.reviewer_id
            or review.decided_at is None
        ):
            return ReleasedResult(
                status="pending_review",
                notice=NOTICES["pending_review"],
                **base,
            )

        if review.status == "modified":
            if (
                job.workflow != "full_analysis"
                or state.summary is None
                or not review.replacement_text
                or len(review.replacement_text.strip()) < 20
            ):
                return ReleasedResult(
                    status="pending_review",
                    notice=NOTICES["pending_review"],
                    **base,
                )

    summary = state.summary

    if (
        requires_review
        and review is not None
        and review.status == "modified"
    ):
        edited = summary.model_copy(
            update={
                "overview": review.replacement_text,
                "overview_source": "reviewer",
            }
        )

        summary = edited.model_copy(
            update={
                "markdown": render_markdown(edited),
            }
        )

    return ReleasedResult(
        status="released",
        reviewed=requires_review,
        reviewer_note=(
            review.note
            if requires_review and review is not None
            else None
        ),
        legal_answer=_public(state.legal_answer),
        document_answer=_public(state.document_answer),
        summary=summary,
        recommendations=list(state.recommendations),
        warnings=list(state.warnings),
        orchestration=_build_orchestration(state),
        **base,
    )

