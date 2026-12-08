import logging

from app.agents.base_agent import BaseAgent
from app.agents.risk.prompts import build_messages
from app.agents.risk.schemas import (
    CandidateRisk,
    ReviewedRisk,
    RiskDraft,
    RiskInput,
    RiskReport,
)
from app.business_logic.risk_rules import (
    evaluate_risks,
    load_risk_rules,
)
from app.business_logic.scoring_engine import score_risks
from app.rule_governance.fallback import legacy_rule_fallback_allowed
from app.schemas.document import BuiltContext
from app.utils.text_utils import good_refs, norm

logger = logging.getLogger(__name__)

EXPLAINABLE = ("triggered", "needs_review")

UNASSESSED_ACTION = (
    "Not enough evidence to assess this risk. "
    "Run a targeted search or review the document manually."
)

MAX_OUTPUT_TOKENS = 1200


def _ground_candidates(
    candidates: list[CandidateRisk],
    context: BuiltContext,
) -> tuple[list[CandidateRisk], int]:
    lookup = {
        evidence.label: norm(evidence.text)
        for evidence in context.evidence
    }

    kept: list[CandidateRisk] = []

    for candidate in candidates:
        refs = good_refs(candidate.evidence, lookup)

        if refs:
            kept.append(
                candidate.model_copy(
                    update={"evidence": refs}
                )
            )

    return kept, len(candidates) - len(kept)


class RiskAgent(BaseAgent[RiskInput, RiskReport]):
    name = "risk"
    description = (
        "Scores contract risks with deterministic rules "
        "and explains them"
    )
    input_schema = RiskInput
    output_schema = RiskReport

    async def execute(self, data: RiskInput) -> RiskReport:
        if data.rules is not None:
            rules = data.rules
        else:
            if not legacy_rule_fallback_allowed():
                raise RuntimeError(
                    "Governed risk rules are required"
                )

            rules = load_risk_rules()

        # Deterministic: final.
        findings = evaluate_risks(data.analysis, rules)
        score = score_risks(findings)

        to_explain = [
            finding
            for finding in findings
            if finding.outcome in EXPLAINABLE
        ]

        context = data.context

        use_candidates = (
            data.include_candidates
            and context is not None
            and bool(context.evidence)
        )

        explanations = {}
        candidates: list[CandidateRisk] = []
        dropped = 0

        if to_explain or use_candidates:
            draft = await self.ask_structured(
                build_messages(
                    to_explain,
                    context.text if use_candidates else None,
                ),
                RiskDraft,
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
                    "Risk agent: %d findings got no explanation",
                    len(missing),
                )

            if use_candidates:
                candidates, dropped = _ground_candidates(
                    draft.candidates,
                    context,
                )

                if dropped:
                    logger.warning(
                        "Risk agent dropped %d unverified candidates",
                        dropped,
                    )

        reviewed = []

        for finding in findings:
            explanation = explanations.get(finding.rule_id)

            action = (
                explanation.suggested_action
                if explanation
                else None
            )

            if finding.outcome == "unassessed":
                action = UNASSESSED_ACTION

            reviewed.append(
                ReviewedRisk(
                    **finding.model_dump(),
                    explanation=(
                        explanation.explanation
                        if explanation
                        else None
                    ),
                    suggested_action=action,
                )
            )

        return RiskReport(
            document_id=data.document_id,
            findings=reviewed,
            score=score,
            candidates=candidates,
            candidates_dropped=dropped,
            rules_evaluated=len(rules),
        )