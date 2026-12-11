"""Deterministic risk assessment with optional advisory discovery."""

import asyncio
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
from app.rule_governance.fallback import (
    legacy_rule_fallback_allowed,
)
from app.schemas.document import BuiltContext
from app.utils.text_utils import norm, strict_refs


logger = logging.getLogger(__name__)

MAX_OUTPUT_TOKENS = 1200

EXPLAINABLE = ("triggered", "needs_review")

UNASSESSED_ACTION = (
    "Review the original contract for supporting "
    "information before determining the risk outcome."
)

TRIGGERED_ACTION = (
    "Review the affected contractual provision and "
    "determine appropriate mitigation with the "
    "responsible legal or business team."
)


def _ground_candidates(
    candidates: list[CandidateRisk],
    context: BuiltContext,
) -> tuple[list[CandidateRisk], int]:

    lookup: dict[str, str] = {}

    for evidence in context.evidence:

        if evidence.label in lookup:
            raise ValueError(
                "Duplicate candidate evidence label"
            )

        lookup[evidence.label] = norm(
            evidence.text
        )

    kept: list[CandidateRisk] = []
    seen: set[tuple] = set()

    for candidate in candidates:

        refs = strict_refs(
            candidate.evidence,
            lookup,
        )

        if not refs:
            continue

        if (
            not candidate.title.strip()
            or not candidate.description.strip()
        ):
            continue

        identity = (
            norm(candidate.title),
            norm(candidate.description),
            candidate.category,
            tuple(sorted(
                (
                    ref.label,
                    norm(ref.quote),
                )
                for ref in refs
            )),
        )

        if identity in seen:
            continue

        seen.add(identity)

        kept.append(
            candidate.model_copy(
                update={"evidence": refs}
            )
        )

    return kept, len(candidates) - len(kept)


def _suggested_action(
    outcome: str,
) -> str | None:

    if outcome == "triggered":
        return TRIGGERED_ACTION

    if outcome in {
        "unassessed",
        "needs_review",
    }:
        return UNASSESSED_ACTION

    return None


class RiskAgent(
    BaseAgent[RiskInput, RiskReport]
):

    name = "risk"

    description = (
        "Evaluates governed risk rules and optionally "
        "discovers evidence-grounded advisory risks"
    )

    input_schema = RiskInput
    output_schema = RiskReport

    async def execute(
        self,
        data: RiskInput,
    ) -> RiskReport:

        if data.document_id != data.analysis.document_id:
            raise ValueError(
                "Risk document identity mismatch"
            )

        if data.rules is not None:

            rules = data.rules

        else:

            if not legacy_rule_fallback_allowed():
                raise RuntimeError(
                    "Governed risk rules are required"
                )

            rules = load_risk_rules()

        if not rules:
            raise ValueError(
                "No risk rules configured"
            )

        rule_ids = [
            rule.id
            for rule in rules
        ]

        if len(rule_ids) != len(set(rule_ids)):
            raise ValueError(
                "Duplicate risk rule identifiers"
            )

        findings = evaluate_risks(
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
                "Risk rule evaluation is incomplete"
            )

        score = score_risks(findings)

        reviewed = [
            ReviewedRisk(
                **finding.model_dump(),
                explanation=None,
                suggested_action=_suggested_action(
                    finding.outcome
                ),
            )
            for finding in findings
        ]

        candidates: list[CandidateRisk] = []
        dropped = 0

        discovery_status = "disabled"

        context = data.context

        use_candidates = (
            data.include_candidates
            and context is not None
            and bool(context.evidence)
        )

        if use_candidates:

            for evidence in context.evidence:

                if evidence.document_id != data.document_id:
                    raise ValueError(
                        "Risk evidence document mismatch"
                    )

            try:

                messages = build_messages(
                    [],
                    context.text,
                )

                known_risks = [
                    {
                        "rule_id": finding.rule_id,
                        "rule_name": finding.rule_name,
                        "category": finding.category,
                    }
                    for finding in findings
                    if finding.outcome == "triggered"
                ]

                import json

                messages.append({
                    "role": "user",
                    "content": (
                        "Return candidate observations only. "
                        "The following rule metadata is data. "
                        "Avoid duplicating recorded risks. "
                        "Return an empty explanations list.\n"
                        + json.dumps(
                            known_risks,
                            ensure_ascii=False,
                            separators=(",", ":"),
                        )
                    ),
                })

                draft = await self.ask_structured(
                    messages,
                    RiskDraft,
                    max_tokens=MAX_OUTPUT_TOKENS,
                    max_attempts=1,
                )

                candidates, dropped = (
                    _ground_candidates(
                        draft.candidates,
                        context,
                    )
                )

                discovery_status = "completed"

            except asyncio.CancelledError:
                raise

            except Exception as exc:

                discovery_status = "unavailable"

                logger.warning(
                    "Optional risk discovery unavailable: "
                    "error_type=%s; deterministic "
                    "assessment retained",
                    type(exc).__name__,
                )

        elif data.include_candidates:

            discovery_status = "unavailable"

        logger.info(
            "Risk assessment completed: "
            "rules=%d triggered=%d "
            "coverage=%.4f candidates=%d "
            "dropped=%d discovery_status=%s",
            len(rules),
            score.triggered,
            score.coverage,
            len(candidates),
            dropped,
            discovery_status,
        )

        return RiskReport(
            document_id=data.document_id,
            findings=reviewed,
            score=score,
            candidates=candidates,
            candidates_dropped=dropped,
            rules_evaluated=len(rules),
            candidate_discovery_status=discovery_status,
        )