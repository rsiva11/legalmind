import logging

from app.agents.base_agent import BaseAgent
from app.agents.compliance.prompts import build_messages
from app.agents.compliance.schemas import (
    ComplianceExplanationDraft,
    ComplianceInput,
    ComplianceReport,
    ReviewedFinding,
)
from app.business_logic.compliance_rules import evaluate, load_rules
from app.rule_governance.fallback import legacy_rule_fallback_allowed

logger = logging.getLogger(__name__)

EXPLAINABLE = ("non_compliant", "needs_review")
NOT_FOUND_ACTION = (
    "Run a targeted search of the document or review it manually "
    "before drawing a conclusion."
)
MAX_OUTPUT_TOKENS = 1200


class ComplianceAgent(BaseAgent[ComplianceInput, ComplianceReport]):
    name = "compliance"
    description = (
        "Evaluates a contract analysis against policy rules "
        "and explains the findings"
    )
    input_schema = ComplianceInput
    output_schema = ComplianceReport

    async def execute(self, data: ComplianceInput) -> ComplianceReport:
        if data.rules is not None:
            rules = data.rules
        else:
            if not legacy_rule_fallback_allowed():
                raise RuntimeError(
                    "Governed compliance rules are required"
                )

            rules = load_rules()

        # Deterministic: statuses are final here.
        findings = evaluate(data.analysis, rules)

        to_explain = [
            finding
            for finding in findings
            if finding.status in EXPLAINABLE
        ]

        explanations = {}

        if to_explain:
            draft = await self.ask_structured(
                build_messages(to_explain),
                ComplianceExplanationDraft,
                max_tokens=MAX_OUTPUT_TOKENS,
            )

            allowed = {
                finding.rule_id
                for finding in to_explain
            }

            explanations = {
                explanation.rule_id: explanation
                for explanation in draft.explanations
                if explanation.rule_id in allowed
            }

            missing = allowed - explanations.keys()

            if missing:
                logger.warning(
                    "Compliance agent: %d findings got no explanation",
                    len(missing),
                )

        reviewed: list[ReviewedFinding] = []

        for finding in findings:
            explanation = explanations.get(finding.rule_id)

            action = (
                explanation.suggested_action
                if explanation
                else None
            )

            if finding.status == "not_found":
                action = NOT_FOUND_ACTION

            reviewed.append(
                ReviewedFinding(
                    **finding.model_dump(),
                    explanation=(
                        explanation.explanation
                        if explanation
                        else None
                    ),
                    suggested_action=action,
                )
            )

        counts: dict[str, int] = {}

        for finding in reviewed:
            counts[finding.status] = (
                counts.get(finding.status, 0) + 1
            )

        return ComplianceReport(
            document_id=data.document_id,
            findings=reviewed,
            status_counts=counts,
            rules_evaluated=len(rules),
        )