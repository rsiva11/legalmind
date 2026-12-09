
"""Deterministic rule evaluation using verified contract evidence."""

from collections import Counter
from dataclasses import dataclass

from app.agents.compliance.schemas import (
    ComplianceReport,
    ReviewedFinding,
)
from app.agents.contract.schemas import ContractAnalysis
from app.agents.risk.schemas import (
    ReviewedRisk,
    RiskReport,
)
from app.agents.verification.projection import (
    VerifiedProjection,
    project_verified_analysis,
)
from app.agents.verification.schemas import VerificationReport
from app.business_logic.compliance_rules import evaluate
from app.business_logic.risk_rules import evaluate_risks
from app.business_logic.scoring_engine import score_risks
from app.schemas.compliance import ComplianceRule
from app.schemas.risk import RiskRule


UNCONFIRMED_COMPLIANCE_ACTION = (
    "Review the supporting contractual evidence "
    "before drawing a compliance conclusion."
)

UNCONFIRMED_RISK_ACTION = (
    "Review the supporting contractual evidence "
    "before determining the risk outcome."
)


@dataclass(frozen=True)
class VerifiedEvaluation:
    """Recomputed reports and their verified evidence projection."""

    projection: VerifiedProjection

    compliance: ComplianceReport | None

    risk: RiskReport | None

    changed_finding_ids: tuple[str, ...]


def _validate_rules(rules, category: str) -> None:
    if not rules:
        raise ValueError(
            f"No {category} rules supplied"
        )

    identifiers = [
        rule.id
        for rule in rules
    ]

    if len(identifiers) != len(set(identifiers)):
        raise ValueError(
            f"Duplicate {category} rule identifiers"
        )


def _validate_report(
    report,
    document_id: str,
    rules,
    category: str,
) -> None:
    if report.document_id != document_id:
        raise ValueError(
            f"{category} report document mismatch"
        )

    expected_ids = {
        rule.id
        for rule in rules
    }

    actual_ids = [
        finding.rule_id
        for finding in report.findings
    ]

    if len(actual_ids) != len(set(actual_ids)):
        raise ValueError(
            f"Duplicate {category} finding identifiers"
        )

    if set(actual_ids) != expected_ids:
        raise ValueError(
            f"{category} report rule coverage mismatch"
        )

    if report.rules_evaluated != len(rules):
        raise ValueError(
            f"{category} report rule count mismatch"
        )


def _base_data(
    finding,
    excluded_fields: set[str],
) -> dict:
    return finding.model_dump(
        exclude=excluded_fields,
        mode="python",
    )


def _recompute_compliance(
    analysis: ContractAnalysis,
    original: ComplianceReport,
    rules: list[ComplianceRule],
) -> tuple[ComplianceReport, list[str]]:

    _validate_rules(
        rules,
        "compliance",
    )

    _validate_report(
        original,
        analysis.document_id,
        rules,
        "compliance",
    )

    previous = {
        finding.rule_id: finding
        for finding in original.findings
    }

    evaluated = evaluate(
        analysis,
        rules,
    )

    reviewed: list[ReviewedFinding] = []

    changed: list[str] = []

    for finding in evaluated:
        old = previous[finding.rule_id]

        unchanged = (
            _base_data(
                old,
                {
                    "explanation",
                    "suggested_action",
                },
            )
            == finding.model_dump(mode="python")
        )

        if not unchanged:
            changed.append(
                f"compliance:{finding.rule_id}"
            )

        action = (
            old.suggested_action
            if unchanged
            else None
        )

        if finding.status in {
            "not_found",
            "needs_review",
        }:
            action = UNCONFIRMED_COMPLIANCE_ACTION

        reviewed.append(
            ReviewedFinding(
                **finding.model_dump(),
                explanation=(
                    old.explanation
                    if unchanged
                    else None
                ),
                suggested_action=action,
            )
        )

    counts = dict(
        Counter(
            finding.status
            for finding in reviewed
        )
    )

    report = ComplianceReport(
        document_id=analysis.document_id,
        findings=reviewed,
        status_counts=counts,
        rules_evaluated=len(rules),
    )

    return report, changed


def _recompute_risk(
    analysis: ContractAnalysis,
    original: RiskReport,
    rules: list[RiskRule],
) -> tuple[RiskReport, list[str]]:

    _validate_rules(
        rules,
        "risk",
    )

    _validate_report(
        original,
        analysis.document_id,
        rules,
        "risk",
    )

    previous = {
        finding.rule_id: finding
        for finding in original.findings
    }

    evaluated = evaluate_risks(
        analysis,
        rules,
    )

    reviewed: list[ReviewedRisk] = []

    changed: list[str] = []

    for finding in evaluated:
        old = previous[finding.rule_id]

        unchanged = (
            _base_data(
                old,
                {
                    "explanation",
                    "suggested_action",
                },
            )
            == finding.model_dump(mode="python")
        )

        if not unchanged:
            changed.append(
                f"risk:{finding.rule_id}"
            )

        action = (
            old.suggested_action
            if unchanged
            else None
        )

        if finding.outcome in {
            "unassessed",
            "needs_review",
        }:
            action = UNCONFIRMED_RISK_ACTION

        reviewed.append(
            ReviewedRisk(
                **finding.model_dump(),
                explanation=(
                    old.explanation
                    if unchanged
                    else None
                ),
                suggested_action=action,
            )
        )

    score = score_risks(reviewed)

    report = RiskReport(
        document_id=analysis.document_id,
        findings=reviewed,
        score=score,

        # Preserve original candidate positions.
        # Candidates remain unverified suggestions.
        # Release filtering is handled separately.
        candidates=[
            candidate.model_copy(deep=True)
            for candidate in original.candidates
        ],

        candidates_dropped=(
            original.candidates_dropped
        ),

        rules_evaluated=len(rules),
    )

    return report, changed


def recompute_verified_reports(
    *,
    analysis: ContractAnalysis,
    verification: VerificationReport,
    compliance: ComplianceReport | None = None,
    risk: RiskReport | None = None,
    compliance_rules: list[ComplianceRule] | None = None,
    risk_rules: list[RiskRule] | None = None,
) -> VerifiedEvaluation:
    """Recompute reports using explicitly verified contract items.

    Never reload rule configurations here. The caller must supply
    the same governed rules used in the original workflow.

    Original analysis and reports are never mutated.
    """

    projection = project_verified_analysis(
        analysis,
        verification,
    )

    verified_analysis = projection.analysis

    compliance_result = None
    risk_result = None

    changed: list[str] = []

    if compliance is not None:
        if compliance_rules is None:
            raise ValueError(
                "Original compliance rules are required"
            )

        compliance_result, compliance_changes = (
            _recompute_compliance(
                verified_analysis,
                compliance,
                compliance_rules,
            )
        )

        changed.extend(
            compliance_changes
        )

    if risk is not None:
        if risk_rules is None:
            raise ValueError(
                "Original risk rules are required"
            )

        risk_result, risk_changes = (
            _recompute_risk(
                verified_analysis,
                risk,
                risk_rules,
            )
        )

        changed.extend(
            risk_changes
        )

    return VerifiedEvaluation(
        projection=projection,
        compliance=compliance_result,
        risk=risk_result,
        changed_finding_ids=tuple(changed),
    )
