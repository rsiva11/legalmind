"""Deterministic coverage-aware human-review escalation."""

from datetime import date
from typing import TYPE_CHECKING

from pydantic import BaseModel

from app.business_logic.contract_rules import analyze_dates
from app.config import get_settings
from app.utils.time_utils import utc_now


if TYPE_CHECKING:
    from app.orchestration.state import WorkflowState


MESSAGES: dict[str, str] = {
    "verification_failed": (
        "The automated verification of this analysis failed."
    ),
    "items_withheld": (
        "Some extracted items could not be verified "
        "and were withheld from the report."
    ),
    "extraction_incomplete": (
        "Contract extraction is incomplete. Missing "
        "contractual information requires human review."
    ),
    "extraction_coverage_unknown": (
        "Contract extraction completeness could "
        "not be established."
    ),
    "context_truncated": (
        "Retrieved contract context was truncated. "
        "Some contractual provisions may not have "
        "been assessed."
    ),
    "extraction_items_dropped": (
        "Contractual findings were excluded because "
        "their supporting evidence could not be established."
    ),
    "high_severity_noncompliance": (
        "A high-severity compliance rule was not met."
    ),
    "compliance_needs_review": (
        "A compliance rule could not be judged "
        "automatically and requires human review."
    ),
    "high_risk_level": (
        "The risk level from verified items is "
        "high or critical."
    ),
    "risk_assessment_incomplete": (
        "One or more configured risk rules remain "
        "unassessed. Recorded risk may understate "
        "the actual contractual exposure."
    ),
    "low_risk_coverage": (
        "Too few risk rules could be assessed, "
        "so the risk level may be understated."
    ),
    "many_unresolved_rules": (
        "Many compliance rules could not be "
        "resolved from the retrieved text."
    ),
    "suspicious_document_content": (
        "Passages of the document were withheld "
        "as suspicious or inconsistent and were not used."
    ),
    "guardrail_intervention": (
        "An automated safety check replaced "
        "or removed model-written text."
    ),
    "guardrail_failure": (
        "The job was stopped by an automated safety check."
    ),
    "step_skipped": (
        "A step of the analysis failed and was skipped, "
        "so part of the report is missing."
    ),
    "candidate_risks_present": (
        "Unverified risk suggestions were produced "
        "and require human judgement."
    ),
    "contract_expiring": (
        "The contract has expired or expires within 30 days."
    ),
    "ambiguous_date": (
        "A contract date is written in an ambiguous "
        "format and was not interpreted."
    ),
    "escalation_error": (
        "The review check could not run, so "
        "this result is marked for review."
    ),
}


AMBIGUOUS_DATE_REASONS = frozenset({
    "effective_date_ambiguous",
    "term_ambiguous_date",
})

INTERVENTION_CODES = frozenset({
    "text_replaced",
    "candidate_dropped",
})


class EscalationDecision(BaseModel):
    needs_human_review: bool
    codes: list[str]
    reasons: list[str]


def _decision(
    codes: set[str],
) -> EscalationDecision:
    ordered = [
        code
        for code in MESSAGES
        if code in codes
    ]

    return EscalationDecision(
        needs_human_review=bool(ordered),
        codes=ordered,
        reasons=[
            MESSAGES[code]
            for code in ordered
        ],
    )


def error_decision() -> EscalationDecision:
    return _decision({"escalation_error"})


def _risk_view(
    state: "WorkflowState",
) -> tuple[str, float] | None:
    summary = state.summary

    if (
        summary is not None
        and summary.risk is not None
    ):
        return (
            summary.risk.level,
            summary.risk.coverage,
        )

    if state.risk is not None:
        return (
            state.risk.score.level,
            state.risk.score.coverage,
        )

    return None


def _check_extraction(
    state: "WorkflowState",
    codes: set[str],
) -> None:
    contract = state.contract

    if contract is None:
        return

    if contract.context_truncated:
        codes.add("context_truncated")

    if contract.dropped_unverified > 0:
        codes.add("extraction_items_dropped")

    if not contract.evidence_labels:
        codes.add("extraction_incomplete")

    completeness = getattr(
        contract,
        "completeness",
        None,
    )

    if completeness is None:
        codes.add("extraction_coverage_unknown")
        return

    status = getattr(
        completeness,
        "status",
        "unknown",
    )

    if status == "unknown":
        codes.add("extraction_coverage_unknown")

    elif status != "complete":
        codes.add("extraction_incomplete")


def _check_risk(
    state: "WorkflowState",
    codes: set[str],
    minimum_coverage: float,
) -> None:
    view = _risk_view(state)

    if view is not None:
        level, coverage = view

        if level in {"high", "critical"}:
            codes.add("high_risk_level")

        if coverage < minimum_coverage:
            codes.add("low_risk_coverage")

        if coverage < 1.0 or level == "not_assessed":
            codes.add("risk_assessment_incomplete")

    if (
        state.summary is not None
        and state.summary.risk is not None
        and not state.summary.risk.complete
    ):
        codes.add("risk_assessment_incomplete")

    if state.risk is not None:
        score = state.risk.score

        if (
            not score.complete
            or score.unassessed > 0
            or score.needs_review > 0
        ):
            codes.add("risk_assessment_incomplete")

        if score.level in {"high", "critical"}:
            codes.add("high_risk_level")


def evaluate_escalation(
    state: "WorkflowState",
    today: date | None = None,
) -> EscalationDecision:
    """Evaluate mandatory review conditions."""

    settings = get_settings()
    today = today or utc_now().date()

    codes: set[str] = set()

    _check_extraction(state, codes)

    verification = state.verification

    if verification is not None:
        if (
            verification.result == "fail"
            or not verification.semantic_checked
        ):
            codes.add("verification_failed")

        if verification.withheld_item_ids:
            codes.add("items_withheld")

    compliance = state.compliance

    if (
        compliance is not None
        and compliance.findings
    ):
        if any(
            finding.status == "non_compliant"
            and finding.severity == "high"
            for finding in compliance.findings
        ):
            codes.add(
                "high_severity_noncompliance"
            )

        if any(
            finding.status == "needs_review"
            for finding in compliance.findings
        ):
            codes.add("compliance_needs_review")

        unresolved = sum(
            1
            for finding in compliance.findings
            if finding.status in {
                "not_found",
                "needs_review",
            }
        )

        unresolved_share = (
            unresolved / len(compliance.findings)
        )

        if (
            unresolved_share
            >= settings.escalation_max_unresolved_share
        ):
            codes.add("many_unresolved_rules")

    _check_risk(
        state,
        codes,
        settings.escalation_min_risk_coverage,
    )

    for finding in state.guardrail_findings:
        if (
            finding.guardrail == "retrieval"
            and finding.action == "block"
        ):
            codes.add(
                "suspicious_document_content"
            )

        if finding.code in INTERVENTION_CODES:
            codes.add("guardrail_intervention")

    if (
        state.failed_step is not None
        and state.failed_step.startswith("guardrail:")
    ):
        codes.add("guardrail_failure")

    if state.document_withheld_count > 0:
        codes.add(
            "suspicious_document_content"
        )

    if (
        state.failed_step is None
        and any(
            step.status == "failed"
            for step in state.steps
        )
    ):
        codes.add("step_skipped")

    if (
        state.risk is not None
        and state.risk.candidates
    ):
        codes.add("candidate_risks_present")

    if (
        state.contract is not None
        and verification is not None
    ):
        withheld = set(
            verification.withheld_item_ids
        )

        eligible = (
            verification.result != "fail"
            and verification.semantic_checked
        )

        verified_ids = {
            item.item_id
            for item in verification.items
            if eligible
            and item.verdict == "verified"
            and item.item_id not in withheld
        }

        dates = analyze_dates(
            state.contract,
            today,
            verified_ids,
        )

        if dates.status in {
            "expired",
            "expiring_30",
        }:
            codes.add("contract_expiring")

        if (
            AMBIGUOUS_DATE_REASONS
            & set(dates.reasons)
        ):
            codes.add("ambiguous_date")

    return _decision(codes)
