"""Authorized release of verified LegalMind analysis results."""

from __future__ import annotations

import re

from typing import Literal

from pydantic import BaseModel, Field

from app.agents.document_qa.schemas import DocumentAnswer
from app.agents.legal_assistant.schemas import LegalAnswer
from app.agents.summary.agent import render_markdown
from app.agents.summary.schemas import SummaryReport
from app.business_logic.recommendation_engine import Recommendation
from app.config import get_settings
from app.llm.model_config import calculate_cost_usd
from app.orchestration.task_manager import Job
from app.orchestration.analysis_progress import AnalysisProgressSnapshot
from app.schemas.review import Review


NOTICES = {
    "running": (
        "Your request is still being processed."
    ),
    "failed": (
        "The request could not be completed."
    ),
    "pending_review": (
        "This result is waiting for human review "
        "before it can be shown."
    ),
    "rejected": (
        "A reviewer did not approve this result, "
        "so it cannot be shown."
    ),
    "flagged": (
        "This result was flagged for review "
        "and has not been reviewed yet."
    ),
}


PRIORITY_ORDER = {
    "critical": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
}

PRIORITY_LABELS = {
    "critical": "P0 - Critical",
    "high": "P1 - High",
    "medium": "P2 - Medium",
    "low": "P3 - Low",
}


EVIDENCE_LABEL_PATTERN = re.compile(
    r"^E\d+$"
)

CITATION_PATTERN = re.compile(
    r"^(E\d+)(?:\s+p\.(\d+))?$"
)


VERIFICATION_FAILURE_TEXT = (
    "The automated contractual assessment could not "
    "be sufficiently verified. Review the original "
    "document with a qualified legal professional "
    "before relying on substantive findings."
)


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

    counts: dict[str, int] = Field(
        default_factory=dict
    )

    withheld_count: int = 0

    issue_codes: list[str] = Field(
        default_factory=list
    )

    semantic_coverage_complete: bool | None = None

    verified_count: int = 0

    assessed_items: int = 0


class StatutoryRef(BaseModel):

    source_title: str

    page_number: int | None = None

    source_url: str | None = None


class OrchestrationSummary(BaseModel):

    duration_ms: int

    total_llm_calls: int

    total_tokens: int

    estimated_cost_usd: float

    steps: list[AgentTraceStep] = Field(
        default_factory=list
    )

    verification: VerificationSummary | None = None

    legal_references: list[StatutoryRef] = Field(
        default_factory=list
    )

    guardrail_blocks: int = 0

    guardrail_flags: int = 0

    needs_human_review: bool = False

    review_codes: list[str] = Field(
        default_factory=list
    )

    review_reasons: list[str] = Field(
        default_factory=list
    )


class ReleasedResult(BaseModel):
    """Restricted public representation of an authorized job."""

    job_id: str

    workflow: str

    status: Literal[
        "running",
        "failed",
        "pending_review",
        "rejected",
        "released",
    ]

    notice: str | None = None

    reviewed: bool = False

    reviewer_note: str | None = None

    legal_answer: LegalAnswer | None = None

    document_answer: DocumentAnswer | None = None

    summary: SummaryReport | None = None

    recommendations: list[Recommendation] = Field(
        default_factory=list
    )

    warnings: list[str] = Field(
        default_factory=list
    )

    orchestration: OrchestrationSummary | None = None

    progress: AnalysisProgressSnapshot | None = None


def _public(answer):
    """Exclude internal rejection diagnostics."""

    if answer is None:
        return None

    return answer.model_copy(
        update={
            "rejected_reason": None,
        }
    )


def _has_verified_summary(
    state,
    summary: SummaryReport | None,
) -> bool:

    verification = state.verification

    return bool(
        summary is not None
        and verification is not None

        and summary.document_id
        == state.document_id

        and verification.document_id
        == state.document_id

        and summary.status in {
            "ok",
            "ok_with_gaps",
        }

        and summary.verification_result
        == verification.result

        and verification.result in {
            "pass",
            "pass_with_warnings",
        }

        and verification.semantic_checked

        and any(
            item.kind != "candidate"
            and item.verdict == "verified"
            and item.item_id
            not in verification.withheld_item_ids
            for item in verification.items
        )
    )


def _summary_evidence(
    summary: SummaryReport,
) -> dict[str, str]:
    """Resolve recommendation citations from released findings."""

    lines = [
        *summary.key_facts,
        *summary.compliance,
    ]

    if summary.risk is not None:

        lines.extend(
            summary.risk.lines
        )

    resolved: dict[str, str] = {}

    conflicts: set[str] = set()

    for line in lines:

        for citation in line.citations:

            match = CITATION_PATTERN.fullmatch(
                citation.strip()
            )

            if match is None:
                continue

            label = match.group(1)

            page = match.group(2)

            display = (
                f"{label} p.{page}"
                if page
                else label
            )

            previous = resolved.get(
                label
            )

            if previous is None:

                resolved[label] = display

            elif (
                previous != display
                and previous != label
                and display != label
            ):

                conflicts.add(label)

            elif previous == label:

                resolved[label] = display

    for label in conflicts:

        resolved.pop(
            label,
            None,
        )

    return resolved


def _verification_failure_recommendation() -> Recommendation:

    return Recommendation(
        code="verification_failed",

        text=(
            "P0 - Critical: "
            + VERIFICATION_FAILURE_TEXT
        ),

        source="review",

        priority="critical",
    )


def _valid_statutory_reference(
    state,
    recommendation: Recommendation,
) -> bool:
    """Check source identity and retrieved page provenance."""

    research = state.research

    if (
        research is None
        or research.status != "found"
        or not state.jurisdiction
        or not recommendation.statutory_source
        or not recommendation.statutory_section
        or recommendation.statutory_page is None
    ):

        return False

    section = recommendation.statutory_section.strip()

    match = re.fullmatch(
        r"(Section|Article)\s+"
        r"(\d{1,5}[A-Za-z]?"
        r"(?:\([A-Za-z0-9]+\))*)",
        section,
        flags=re.IGNORECASE,
    )

    if match is None:
        return False

    kind = match.group(1)

    number = match.group(2)

    pattern = re.compile(
        rf"\b{re.escape(kind)}\s+"
        rf"{re.escape(number)}"
        r"(?![\w(])",
        flags=re.IGNORECASE,
    )

    return any(
        passage.source_title
        == recommendation.statutory_source

        and passage.page_number
        == recommendation.statutory_page

        and passage.jurisdiction.upper()
        == state.jurisdiction.upper()

        and bool(
            pattern.search(passage.text)
        )

        for passage in research.passages
    )


def _finding_available(
    state,
    recommendation: Recommendation,
) -> bool:
    """Check finding identity and current verified rule outcome."""

    if not recommendation.ref:
        return False

    code = recommendation.code

    if code.startswith("compliance:"):

        report = state.compliance

        expected = code.split(
            ":",
            1,
        )[1]

        if expected not in {
            "non_compliant",
            "needs_review",
            "not_found",
        }:

            return False

        outcome_field = "status"

        finding_id = (
            f"compliance:{recommendation.ref}"
        )

    elif code.startswith("risk:"):

        report = state.risk

        expected = code.split(
            ":",
            1,
        )[1]

        if expected not in {
            "triggered",
            "needs_review",
            "unassessed",
        }:

            return False

        outcome_field = "outcome"

        finding_id = (
            f"risk:{recommendation.ref}"
        )

    else:

        return False

    if (
        report is None
        or report.document_id
        != state.document_id
        or state.verification is None
    ):

        return False

    if (
        finding_id
        in state.verification.withheld_finding_ids
    ):

        return False

    matches = [
        finding
        for finding in report.findings
        if finding.rule_id == recommendation.ref
    ]

    if len(matches) != 1:
        return False

    finding = matches[0]

    if (
        getattr(finding, outcome_field)
        != expected
    ):

        return False

    if expected in {
        "triggered",
        "non_compliant",
    }:

        actual_labels = {
            evidence.label
            for evidence in finding.evidence
        }

        supplied_labels = set(
            recommendation.evidence_labels
        )

        if (
            not supplied_labels
            or not supplied_labels.issubset(
                actual_labels
            )
        ):

            return False

    return True


def _format_recommendation(
    recommendation: Recommendation,
    evidence: dict[str, str],
) -> Recommendation | None:
    """Build consistent public text for React, PDF and Markdown."""

    text = recommendation.text.strip()

    if not text:
        return None

    priority = recommendation.priority

    prefix = PRIORITY_LABELS.get(
        priority,
        "P2 - Medium",
    )

    labels = list(dict.fromkeys(
        label
        for label in recommendation.evidence_labels
        if EVIDENCE_LABEL_PATTERN.fullmatch(label)
        and label in evidence
    ))

    if recommendation.evidence_labels:

        if set(labels) != set(
            recommendation.evidence_labels
        ):

            # Do not publish a recommendation carrying
            # unresolved or unauthorized citations.
            return None

    formatted = (
        f"{prefix}: {text}"
    )

    if labels:

        resolved = "; ".join(
            evidence[label]
            for label in labels
        )

        formatted += (
            "\nSupporting contract evidence: "
            f"{resolved}."
        )

    if recommendation.statutory_section:

        formatted += (
            "\nStatutory applicability: "
            "Not determined. Confirm the current law, "
            "scope and relevant exceptions."
        )

    return recommendation.model_copy(
        update={
            "text": formatted,
            "evidence_labels": labels,
        },
        deep=True,
    )


def _released_recommendations(
    state,
    summary: SummaryReport | None,
) -> list[Recommendation]:
    """Return only authorized and evidence-compatible actions."""

    if state.workflow != "full_analysis":

        return [
            recommendation.model_copy(deep=True)
            for recommendation in state.recommendations
            if recommendation.source == "review"
        ]

    if not _has_verified_summary(
        state,
        summary,
    ):

        return [
            _verification_failure_recommendation()
        ]

    evidence = _summary_evidence(
        summary
    )

    recommendations = sorted(
        state.recommendations,

        key=lambda item: (
            PRIORITY_ORDER.get(
                item.priority,
                2,
            )
        ),
    )

    out: list[Recommendation] = []

    seen: set[tuple] = set()

    for recommendation in recommendations:

        if recommendation.source == "finding":

            if not _finding_available(
                state,
                recommendation,
            ):

                continue

        elif (
            recommendation.code
            == "statutory:applicability_review"
        ):

            if not _valid_statutory_reference(
                state,
                recommendation,
            ):

                continue

        elif recommendation.source == "review":

            if (
                recommendation.code
                not in state.review_codes

                and recommendation.code
                != "risk_assessment_incomplete"
            ):

                continue

        formatted = _format_recommendation(
            recommendation,
            evidence,
        )

        if formatted is None:
            continue

        identity = (
            formatted.code,
            formatted.ref,
            " ".join(
                formatted.text.casefold().split()
            ),
        )

        if identity in seen:
            continue

        seen.add(identity)

        out.append(
            formatted
        )

    return out


def _verification_summary(
    state,
) -> VerificationSummary | None:

    verification = state.verification

    if verification is None:
        return None

    issue_codes = list(dict.fromkeys(
        issue.code
        for issue in verification.issues
    ))

    incomplete_codes = {
        "semantic_batch_failed",
        "semantic_budget_limited",
        "semantic_coverage_incomplete",
        "semantic_check_failed",
        "semantic_check_skipped",
    }

    coverage_complete = None

    if not verification.semantic_checked:

        coverage_complete = False

    elif incomplete_codes.intersection(
        issue_codes
    ):

        coverage_complete = False

    verified_count = sum(
        item.verdict == "verified"
        and item.item_id
        not in verification.withheld_item_ids
        for item in verification.items
    )

    return VerificationSummary(
        result=verification.result,

        semantic_checked=(
            verification.semantic_checked
        ),

        counts=dict(
            verification.counts
        ),

        withheld_count=len(
            verification.withheld_item_ids
        ),

        issue_codes=issue_codes,

        semantic_coverage_complete=(
            coverage_complete
        ),

        verified_count=verified_count,

        assessed_items=len(
            verification.items
        ),
    )


def _build_orchestration(
    state,
) -> OrchestrationSummary:

    model_name = get_settings().groq_model

    est_prompt = int(
        state.total_tokens * 0.75
    )

    est_completion = max(
        0,
        state.total_tokens - est_prompt,
    )

    est_cost = calculate_cost_usd(
        model_name,
        est_prompt,
        est_completion,
    )

    references: list[StatutoryRef] = []

    seen: set[tuple] = set()

    if state.research is not None:

        for passage in state.research.passages:

            if (
                state.jurisdiction
                and passage.jurisdiction.upper()
                != state.jurisdiction.upper()
            ):

                continue

            identity = (
                passage.source_id,
                passage.page_number,
            )

            if identity in seen:
                continue

            seen.add(identity)

            references.append(
                StatutoryRef(
                    source_title=(
                        passage.source_title
                    ),

                    page_number=(
                        passage.page_number
                    ),

                    source_url=(
                        passage.source_url
                    ),
                )
            )

    blocks = sum(
        finding.action == "block"
        for finding in state.guardrail_findings
    )

    flags = sum(
        finding.action == "flag"
        for finding in state.guardrail_findings
    )

    return OrchestrationSummary(
        duration_ms=state.duration_ms,

        total_llm_calls=state.total_llm_calls,

        total_tokens=state.total_tokens,

        estimated_cost_usd=est_cost,

        steps=[
            AgentTraceStep(
                agent=step.agent,

                status=step.status,

                duration_ms=step.duration_ms,

                llm_calls=step.llm_calls,

                tokens=step.tokens,

                error_type=step.error_type,
            )
            for step in state.steps
        ],

        verification=_verification_summary(
            state
        ),

        legal_references=references,

        guardrail_blocks=blocks,

        guardrail_flags=flags,

        needs_human_review=(
            state.needs_human_review
        ),

        review_codes=list(
            state.review_codes
        ),

        review_reasons=list(
            state.review_reasons
        ),
    )


def _finalize_summary(
    state,
    summary: SummaryReport | None,
) -> SummaryReport | None:
    """Preserve verification and execution limitations in reports."""

    if summary is None:
        return None

    if not _has_verified_summary(
        state,
        summary,
    ):

        updated = summary.model_copy(
            update={
                "status": "unverified",

                "overview": (
                    "The available contractual analysis "
                    "could not be sufficiently verified."
                ),

                "overview_source": "template",

                "key_facts": [],

                "compliance": [],

                "risk": None,

                "suggestions": [],

                "could_not_confirm": [
                    (
                        "Substantive contractual findings "
                        "were withheld because verification "
                        "requirements were not satisfied."
                    )
                ],
            },
            deep=True,
        )

        return updated.model_copy(
            update={
                "markdown": render_markdown(
                    updated
                ),
            }
        )

    gaps = list(
        summary.could_not_confirm
    )

    if state.verification is not None:

        codes = {
            issue.code
            for issue in state.verification.issues
        }

        if codes.intersection({
            "semantic_batch_failed",
            "semantic_budget_limited",
            "semantic_coverage_incomplete",
        }):

            gaps.append(
                "Semantic verification covered only "
                "part of the available contractual "
                "claims. Unverified claims were withheld."
            )

    if state.risk is not None:

        discovery = (
            state.risk.candidate_discovery_status
        )

        if discovery in {
            "unknown",
            "unavailable",
        }:

            gaps.append(
                "Additional advisory risk discovery "
                "could not be completed or confirmed. "
                "This does not establish an absence "
                "of additional risks."
            )

    if any(
        "recommendations could not be generated"
        in warning.casefold()
        for warning in state.warnings
    ):

        gaps.append(
            "Automated mitigation recommendations "
            "could not be completed."
        )

    gaps = list(dict.fromkeys(
        gap.strip()
        for gap in gaps
        if gap.strip()
    ))

    updated = summary.model_copy(
        update={
            "status": (
                "ok_with_gaps"
                if gaps
                else summary.status
            ),

            "could_not_confirm": gaps,
        },
        deep=True,
    )

    return updated.model_copy(
        update={
            "markdown": render_markdown(
                updated
            ),
        }
    )


def _public_analysis_progress(job: Job) -> AnalysisProgressSnapshot | None:
    """Only fixed stage identifiers, statuses and timestamps may be released."""
    if job.workflow != "full_analysis":
        return None
    if job.status in {"queued", "running"}:
        return job.live_progress or AnalysisProgressSnapshot(job_status=job.status)
    state = job.result
    if (
        state is not None
        and state.request_id == job.job_id
        and state.workflow == job.workflow
        and state.document_id == job.document_id
        and not (job.initiator_id and state.initiator_id and job.initiator_id != state.initiator_id)
        and state.analysis_progress is not None
    ):
        return state.analysis_progress.snapshot(job.status)
    return AnalysisProgressSnapshot(job_status=job.status)


def released_view(
    job: Job,
    review: Review | None,
    *,
    hold: bool | None = None,
) -> ReleasedResult:
    """Release completed results after mandatory review."""

    base = {
        "job_id": job.job_id,

        "workflow": job.workflow,
        "progress": _public_analysis_progress(job),
    }

    def restricted(
        status,
        **kwargs,
    ) -> ReleasedResult:

        return ReleasedResult(
            status=status,

            notice=NOTICES[status],

            **kwargs,

            **base,
        )

    if job.status in {
        "queued",
        "running",
    }:

        return restricted(
            "running"
        )

    state = job.result

    if (
        job.status != "completed"
        or state is None
        or state.status != "completed"
    ):

        return restricted(
            "failed"
        )

    if (
        state.workflow != job.workflow
        or state.document_id != job.document_id
        or state.request_id != job.job_id
    ):

        return restricted(
            "failed"
        )

    if (
        job.initiator_id
        and state.initiator_id
        and job.initiator_id
        != state.initiator_id
    ):

        return restricted(
            "failed"
        )

    if review is not None:

        if (
            review.review_id != job.job_id

            or review.job_id != job.job_id

            or review.workflow != job.workflow

            or review.document_id != job.document_id
        ):

            return restricted(
                "pending_review"
            )

    verification_required = (
        job.workflow == "full_analysis"

        and not _has_verified_summary(
            state,
            state.summary,
        )
    )

    requires_review = (
        state.needs_human_review

        or verification_required

        or review is not None
    )

    if requires_review:

        if (
            review is None
            or review.status == "pending"
        ):

            return restricted(
                "pending_review"
            )

        if review.status == "rejected":

            return restricted(
                "rejected",

                reviewed=True,

                reviewer_note=review.note,
            )

        if (
            review.status
            not in {
                "approved",
                "modified",
            }

            or not review.reviewer_id

            or review.decided_at is None
        ):

            return restricted(
                "pending_review"
            )

        if review.status == "modified":

            if (
                job.workflow != "full_analysis"

                or state.summary is None

                or not review.replacement_text

                or len(
                    review.replacement_text.strip()
                ) < 20

                or verification_required
            ):

                return restricted(
                    "pending_review"
                )

    summary = state.summary

    if (
        requires_review

        and review is not None

        and review.status == "modified"
    ):

        summary = summary.model_copy(
            update={
                "overview": (
                    review.replacement_text.strip()
                ),

                "overview_source": "reviewer",
            },
            deep=True,
        )

    if job.workflow == "full_analysis":

        summary = _finalize_summary(
            state,
            summary,
        )

    recommendations = _released_recommendations(
        state,
        summary,
    )

    return ReleasedResult(
        status="released",

        reviewed=requires_review,

        reviewer_note=(
            review.note
            if requires_review
            and review is not None
            else None
        ),

        legal_answer=(
            _public(state.legal_answer)
            if job.workflow == "legal_question"
            else None
        ),

        document_answer=(
            _public(state.document_answer)
            if job.workflow == "document_qa"
            else None
        ),

        summary=summary,

        recommendations=recommendations,

        warnings=list(
            state.warnings
        ),

        orchestration=_build_orchestration(
            state
        ),

        **base,
    )