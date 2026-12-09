
"""Build evidence-safe public compliance and risk reports.

Stored reports remain unchanged for internal review and audit.
Public report copies exclude unsupported candidate risks and
neutralize withheld deterministic findings.
"""

from collections import Counter

from app.agents.compliance.schemas import ComplianceReport
from app.agents.risk.schemas import RiskReport
from app.agents.verification.schemas import VerificationReport
from app.business_logic.scoring_engine import score_risks
from app.orchestration.state import WorkflowState


WITHHELD_DETAIL = (
    "This finding could not be confirmed from verified "
    "contractual evidence."
)

REVIEW_ACTION = (
    "Review the original contractual evidence before "
    "drawing a conclusion."
)


def _verification_usable(
    verification: VerificationReport | None,
    document_id: str,
) -> bool:
    return (
        verification is not None
        and verification.document_id == document_id
        and verification.result != "fail"
        and verification.semantic_checked
    )


def _withheld_finding(
    verification: VerificationReport | None,
    category: str,
    rule_id: str,
) -> bool:
    if verification is None:
        return True

    withheld = set(verification.withheld_finding_ids)

    return (
        rule_id in withheld
        or f"{category}:{rule_id}" in withheld
    )


def released_compliance(
    state: WorkflowState | None,
) -> ComplianceReport | None:
    if state is None or state.compliance is None:
        return None

    report = state.compliance

    if report.document_id != state.document_id:
        return None

    verification = state.verification

    usable = _verification_usable(
        verification,
        report.document_id,
    )

    findings = []

    for finding in report.findings:
        withheld = (
            not usable
            or _withheld_finding(
                verification,
                "compliance",
                finding.rule_id,
            )
        )

        if withheld:
            finding = finding.model_copy(
                update={
                    "status": "not_found",
                    "detail": WITHHELD_DETAIL,
                    "evidence": [],
                    "explanation": None,
                    "suggested_action": REVIEW_ACTION,
                },
                deep=True,
            )
        else:
            finding = finding.model_copy(deep=True)

        findings.append(finding)

    return report.model_copy(
        update={
            "findings": findings,
            "status_counts": dict(
                Counter(f.status for f in findings)
            ),
            "rules_evaluated": len(findings),
        },
        deep=True,
    )


def released_risk(
    state: WorkflowState | None,
) -> RiskReport | None:
    if state is None or state.risk is None:
        return None

    report = state.risk

    if report.document_id != state.document_id:
        return None

    verification = state.verification

    usable = _verification_usable(
        verification,
        report.document_id,
    )

    findings = []

    for finding in report.findings:
        withheld = (
            not usable
            or _withheld_finding(
                verification,
                "risk",
                finding.rule_id,
            )
        )

        if withheld:
            finding = finding.model_copy(
                update={
                    "outcome": "unassessed",
                    "points": 0,
                    "detail": WITHHELD_DETAIL,
                    "evidence": [],
                    "explanation": None,
                    "suggested_action": REVIEW_ACTION,
                },
                deep=True,
            )
        else:
            finding = finding.model_copy(deep=True)

        findings.append(finding)

    candidates = []

    if usable and verification is not None:
        verdicts = {}
        duplicates = set()

        for item in verification.items:
            if item.item_id in verdicts:
                duplicates.add(item.item_id)

            verdicts[item.item_id] = item

        withheld_items = set(
            verification.withheld_item_ids
        )

        for index, candidate in enumerate(
            report.candidates
        ):
            item_id = f"candidate:{index}"
            item = verdicts.get(item_id)

            if (
                item is not None
                and item.kind == "candidate"
                and item.verdict == "verified"
                and item_id not in duplicates
                and item_id not in withheld_items
            ):
                candidates.append(
                    candidate.model_copy(deep=True)
                )

    removed_candidates = (
        len(report.candidates) - len(candidates)
    )

    return report.model_copy(
        update={
            "findings": findings,
            "score": score_risks(findings),
            "candidates": candidates,
            "candidates_dropped": (
                report.candidates_dropped
                + removed_candidates
            ),
            "rules_evaluated": len(findings),
        },
        deep=True,
    )
