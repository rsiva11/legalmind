"""Deterministic governed compliance assessment."""

import logging

from collections import Counter

from app.agents.base_agent import BaseAgent
from app.agents.compliance.schemas import (
    ComplianceInput,
    ComplianceReport,
    ReviewedFinding,
)
from app.business_logic.compliance_rules import (
    evaluate,
    load_rules,
)
from app.rule_governance.fallback import (
    legacy_rule_fallback_allowed,
)


logger = logging.getLogger(__name__)


EXPLAINABLE = (
    "non_compliant",
    "needs_review",
)

NOT_FOUND_ACTION = (
    "Perform a targeted review of the original "
    "contract before drawing a compliance conclusion."
)

NEEDS_REVIEW_ACTION = (
    "Confirm the relevant contractual wording "
    "and configured requirement through manual review."
)

NON_COMPLIANT_ACTION = (
    "Review the recorded policy exception with "
    "the responsible legal or compliance team. "
    "Determine whether corrective action or an "
    "approved exception is appropriate."
)


def _suggested_action(
    status: str,
) -> str | None:

    if status == "non_compliant":
        return NON_COMPLIANT_ACTION

    if status == "needs_review":
        return NEEDS_REVIEW_ACTION

    if status == "not_found":
        return NOT_FOUND_ACTION

    return None


class ComplianceAgent(
    BaseAgent[ComplianceInput, ComplianceReport]
):

    name = "compliance"

    description = (
        "Evaluates governed compliance rules "
        "using deterministic contractual evidence"
    )

    input_schema = ComplianceInput
    output_schema = ComplianceReport

    async def execute(
        self,
        data: ComplianceInput,
    ) -> ComplianceReport:

        if (
            data.document_id
            != data.analysis.document_id
        ):
            raise ValueError(
                "Compliance document identity mismatch"
            )

        if data.rules is not None:

            rules = data.rules

        else:

            if not legacy_rule_fallback_allowed():
                raise RuntimeError(
                    "Governed compliance rules are required"
                )

            rules = load_rules()

        if not rules:
            raise ValueError(
                "No compliance rules configured"
            )

        rule_ids = [
            rule.id
            for rule in rules
        ]

        if len(rule_ids) != len(set(rule_ids)):
            raise ValueError(
                "Duplicate compliance rule identifiers"
            )

        findings = evaluate(
            data.analysis,
            rules,
        )

        actual_ids = [
            finding.rule_id
            for finding in findings
        ]

        if (
            len(actual_ids) != len(rule_ids)
            or set(actual_ids) != set(rule_ids)
        ):
            raise RuntimeError(
                "Compliance rule evaluation is incomplete"
            )

        reviewed = [
            ReviewedFinding(
                **finding.model_dump(),
                explanation=None,
                suggested_action=_suggested_action(
                    finding.status
                ),
            )
            for finding in findings
        ]

        counts = dict(
            Counter(
                finding.status
                for finding in reviewed
            )
        )

        logger.info(
            "Compliance completed: "
            "rules=%d met=%d unmet=%d "
            "needs_review=%d not_found=%d llm_calls=0",
            len(rules),
            counts.get("compliant", 0),
            counts.get("non_compliant", 0),
            counts.get("needs_review", 0),
            counts.get("not_found", 0),
        )

        return ComplianceReport(
            document_id=data.document_id,
            findings=reviewed,
            status_counts=counts,
            rules_evaluated=len(rules),
        )
