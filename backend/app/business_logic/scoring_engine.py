"""Deterministic coverage-aware contract risk scoring."""

from collections import Counter

from app.config import get_settings
from app.schemas.risk import (
    RiskFinding,
    RiskLevel,
    RiskScore,
)


def score_risks(
    findings: list[RiskFinding],
) -> RiskScore:
    """Score assessed rules without estimating unknown risks.

    When coverage is incomplete, the recorded score
    represents only the assessed configured rules.
    """

    settings = get_settings()

    thresholds = (
        settings.risk_threshold_medium,
        settings.risk_threshold_high,
        settings.risk_threshold_critical,
    )

    if not (
        0 < thresholds[0]
        < thresholds[1]
        < thresholds[2]
        <= 100
    ):
        raise ValueError(
            "Invalid configured risk thresholds"
        )

    identifiers = [
        finding.rule_id
        for finding in findings
    ]

    duplicates = [
        identifier
        for identifier, count in Counter(
            identifiers
        ).items()
        if count > 1
    ]

    if duplicates:
        raise ValueError(
            f"Duplicate risk findings: {duplicates}"
        )

    counts = {
        "triggered": 0,
        "not_triggered": 0,
        "unassessed": 0,
        "needs_review": 0,
        "not_applicable": 0,
    }

    by_category: dict[str, int] = {}

    for finding in findings:
        outcome = finding.outcome

        if outcome not in counts:
            raise ValueError(
                "Unsupported risk outcome"
            )

        if outcome == "triggered":
            if not 0 < finding.points <= 100:
                raise ValueError(
                    f"Invalid triggered risk points: "
                    f"{finding.rule_id}"
                )

        elif finding.points != 0:
            raise ValueError(
                f"Unexpected risk points for unresolved "
                f"or non-triggered rule: {finding.rule_id}"
            )

        if outcome in {
            "triggered",
            "not_triggered",
            "not_applicable",
        } and not finding.evidence:
            raise ValueError(
                f"Assessed risk lacks evidence: "
                f"{finding.rule_id}"
            )

        counts[outcome] += 1

        if outcome == "triggered":
            by_category[finding.category] = (
                by_category.get(
                    finding.category,
                    0,
                )
                + finding.points
            )

    rules_total = len(findings)

    assessed = (
        counts["triggered"]
        + counts["not_triggered"]
    )

    total = min(
        100,
        sum(by_category.values()),
    )

    applicable_total = rules_total - counts["not_applicable"]
    coverage = assessed / applicable_total if applicable_total else 0.0

    # All rules excluded is not an assessed low-risk contract.
    complete = applicable_total > 0 and assessed == applicable_total

    level: RiskLevel

    if assessed == 0:
        level = "not_assessed"

    elif total >= settings.risk_threshold_critical:
        level = "critical"

    elif total >= settings.risk_threshold_high:
        level = "high"

    elif total >= settings.risk_threshold_medium:
        level = "medium"

    else:
        level = "low"

    return RiskScore(
        total_points=total,
        level=level,
        triggered=counts["triggered"],
        not_triggered=counts["not_triggered"],
        unassessed=counts["unassessed"],
        needs_review=counts["needs_review"],
        rules_total=rules_total,
        coverage=coverage,
        complete=complete,
        by_category=by_category,
        not_applicable=counts["not_applicable"],
        applicable_total=applicable_total,
    )
