"""Coverage-aware rule recomputation using verified evidence."""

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

WITHHELD_DETAIL = (
    "Supporting contractual information could not "
    "be verified. The rule outcome remains unresolved "
    "and requires manual review."
)


@dataclass(frozen=True)
class VerifiedEvaluation:

    projection: VerifiedProjection

    compliance: ComplianceReport | None

    risk: RiskReport | None

    changed_finding_ids: tuple[str, ...]


def _validate_rules(
    rules,
    category: str,
) -> None:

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


def _validate_evaluated(
    findings,
    rules,
    category: str,
) -> None:

    actual = [
        finding.rule_id
        for finding in findings
    ]

    expected = {
        rule.id
        for rule in rules
    }

    if (
        len(actual) != len(expected)
        or set(actual) != expected
    ):

        raise RuntimeError(
            f"Incomplete {category} rule recomputation"
        )


def _base_data(
    finding,
) -> dict:

    return finding.model_dump(
        exclude={
            "explanation",
            "suggested_action",
        },
        mode="python",
    )


def _affected_by_verification(
    rule: ComplianceRule,
    original_analysis: ContractAnalysis,
    projection: VerifiedProjection,
) -> bool:
    """Determine whether verification removed rule inputs."""

    excluded = set(
        projection.excluded_item_ids
    )

    if rule.check == "clause_present":

        return any(
            clause.clause_type == rule.clause_type
            and f"clause:{index}" in excluded
            for index, clause in enumerate(
                original_analysis.clauses
            )
        )

    if rule.field is not None:

        return (
            f"fact:{rule.field}"
            in excluded
        )

    return False


def _recompute_compliance(
    original_analysis: ContractAnalysis,
    projection: VerifiedProjection,
    original: ComplianceReport,
    rules: list[ComplianceRule],
) -> tuple[
    ComplianceReport,
    list[str],
]:

    analysis = projection.analysis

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

    rule_by_id = {
        rule.id: rule
        for rule in rules
    }

    evaluated = evaluate(
        analysis,
        rules,
    )

    _validate_evaluated(
        evaluated,
        rules,
        "compliance",
    )

    reviewed: list[ReviewedFinding] = []

    changed: list[str] = []

    for finding in evaluated:

        old = previous[
            finding.rule_id
        ]

        rule = rule_by_id[
            finding.rule_id
        ]

        affected = _affected_by_verification(
            rule,
            original_analysis,
            projection,
        )

        data = finding.model_dump(
            mode="python"
        )

        retained_clause_support = (
            rule.check == "clause_present"
            and finding.status == "compliant"
            and bool(finding.evidence)
        )

        if (
            affected
            and not retained_clause_support
        ):

            data.update(
                status="needs_review",
                detail=WITHHELD_DETAIL,
                evidence=[],
            )

        unchanged = (
            not affected
            and _base_data(old) == data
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

        if data["status"] in {
            "not_found",
            "needs_review",
        }:

            action = (
                UNCONFIRMED_COMPLIANCE_ACTION
            )

        reviewed.append(
            ReviewedFinding(
                **data,
                explanation=(
                    old.explanation
                    if unchanged
                    else None
                ),
                suggested_action=action,
            )
        )

    report = ComplianceReport(
        document_id=analysis.document_id,
        findings=reviewed,
        status_counts=dict(
            Counter(
                finding.status
                for finding in reviewed
            )
        ),
        rules_evaluated=len(rules),
    )

    return (
        report,
        changed,
    )


def _recompute_risk(
    original_analysis: ContractAnalysis,
    projection: VerifiedProjection,
    original: RiskReport,
    rules: list[RiskRule],
) -> tuple[
    RiskReport,
    list[str],
]:

    analysis = projection.analysis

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

    rule_by_id = {
        rule.id: rule
        for rule in rules
    }

    evaluated = evaluate_risks(
        analysis,
        rules,
    )

    _validate_evaluated(
        evaluated,
        rules,
        "risk",
    )

    reviewed: list[ReviewedRisk] = []

    changed: list[str] = []

    for finding in evaluated:

        old = previous[
            finding.rule_id
        ]

        rule = rule_by_id[
            finding.rule_id
        ]

        affected = _affected_by_verification(
            rule,
            original_analysis,
            projection,
        )

        data = finding.model_dump(
            mode="python"
        )

        retained_clause_support = (
            rule.check == "clause_present"
            and finding.outcome == "not_triggered"
            and bool(finding.evidence)
        )

        if (
            affected
            and not retained_clause_support
        ):

            data.update(
                outcome="needs_review",
                points=0,
                detail=WITHHELD_DETAIL,
                evidence=[],
            )

        unchanged = (
            not affected
            and _base_data(old) == data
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

        if data["outcome"] in {
            "unassessed",
            "needs_review",
        }:

            action = (
                UNCONFIRMED_RISK_ACTION
            )

        reviewed.append(
            ReviewedRisk(
                **data,
                explanation=(
                    old.explanation
                    if unchanged
                    else None
                ),
                suggested_action=action,
            )
        )

    score = score_risks(
        reviewed
    )

    report = RiskReport(
        document_id=analysis.document_id,

        findings=reviewed,

        score=score,

        # Preserve candidate positions because verification
        # IDs reference original candidate indexes.
        candidates=[
            candidate.model_copy(
                deep=True
            )
            for candidate in original.candidates
        ],

        candidates_dropped=(
            original.candidates_dropped
        ),

        rules_evaluated=len(rules),

        # Preserve advisory discovery execution metadata.
        candidate_discovery_status=(
            original.candidate_discovery_status
        ),
    )

    return (
        report,
        changed,
    )


def recompute_verified_reports(
    *,
    analysis: ContractAnalysis,
    verification: VerificationReport,
    compliance: ComplianceReport | None = None,
    risk: RiskReport | None = None,
    compliance_rules: list[ComplianceRule] | None = None,
    risk_rules: list[RiskRule] | None = None,
) -> VerifiedEvaluation:
    """Recompute governed rule results using retained evidence."""

    if analysis.document_id != verification.document_id:

        raise ValueError(
            "Verified recomputation document mismatch"
        )

    projection = project_verified_analysis(
        analysis,
        verification,
    )

    compliance_result = None
    risk_result = None

    changed: list[str] = []

    if compliance is not None:

        if compliance_rules is None:

            raise ValueError(
                "Original compliance rules are required"
            )

        (
            compliance_result,
            compliance_changes,
        ) = _recompute_compliance(
            analysis,
            projection,
            compliance,
            compliance_rules,
        )

        changed.extend(
            compliance_changes
        )

    if risk is not None:

        if risk_rules is None:

            raise ValueError(
                "Original risk rules are required"
            )

        (
            risk_result,
            risk_changes,
        ) = _recompute_risk(
            analysis,
            projection,
            risk,
            risk_rules,
        )

        changed.extend(
            risk_changes
        )

    return VerifiedEvaluation(
        projection=projection,
        compliance=compliance_result,
        risk=risk_result,
        changed_finding_ids=tuple(
            dict.fromkeys(changed)
        ),
    )
