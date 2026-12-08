import logging
import re
from collections import Counter
from dataclasses import dataclass

from app.agents.base_agent import BaseAgent
from app.agents.contract.schemas import ContractAnalysis, EvidenceRef
from app.agents.risk.schemas import CandidateRisk
from app.agents.verification.prompts import build_messages
from app.agents.verification.schemas import (
    ItemVerification,
    SemanticDraft,
    SemanticVerdict,
    VerificationInput,
    VerificationIssue,
    VerificationReport,
)
from app.business_logic.compliance_rules import evaluate, load_rules
from app.business_logic.risk_rules import (
    evaluate_risks,
    load_risk_rules,
)
from app.business_logic.scoring_engine import score_risks
from app.rule_governance.fallback import legacy_rule_fallback_allowed
from app.utils.text_utils import norm, numbers_in

logger = logging.getLogger(__name__)

FACT_FIELDS = (
    "effective_date",
    "term_or_expiry",
    "termination_notice",
    "breach_cure_period",
    "non_renewal_notice",
    "payment_terms",
    "governing_law",
)

MAX_OUTPUT_TOKENS = 3000

_RANK = {
    "supported": 0,
    "unclear": 1,
    "unsupported": 2,
}


@dataclass
class Claim:
    item_id: str
    kind: str
    label: str
    claim: str
    refs: list[EvidenceRef]
    value: str | None = None
    name: str | None = None
    field: str | None = None
    clause_type: str | None = None


def build_claims(
    analysis: ContractAnalysis,
    candidates: list[CandidateRisk],
) -> list[Claim]:
    claims: list[Claim] = []

    for field in FACT_FIELDS:
        fact = getattr(analysis, field)

        if fact is not None:
            claims.append(
                Claim(
                    f"fact:{field}",
                    "fact",
                    f"{field}: {fact.value}",
                    (
                        f"The contract states that "
                        f"{field.replace('_', ' ')} is: {fact.value}"
                    ),
                    fact.evidence,
                    value=fact.value,
                    field=field,
                )
            )

    for index, party in enumerate(analysis.parties):
        role = (
            f" (role: {party.role})"
            if party.role
            else ""
        )

        claims.append(
            Claim(
                f"party:{index}",
                "party",
                f"party: {party.name}",
                f"{party.name}{role} is a party to the contract",
                party.evidence,
                name=party.name,
            )
        )

    for index, clause in enumerate(analysis.clauses):
        claims.append(
            Claim(
                f"clause:{index}",
                "clause",
                f"{clause.clause_type} clause",
                (
                    f"The contract contains a "
                    f"{clause.clause_type} clause: {clause.summary}"
                ),
                clause.evidence,
                clause_type=clause.clause_type,
            )
        )

    for index, obligation in enumerate(analysis.obligations):
        deadline = (
            f", deadline: {obligation.deadline}"
            if obligation.deadline
            else ""
        )

        claims.append(
            Claim(
                f"obligation:{index}",
                "obligation",
                f"obligation of {obligation.obligated_party}",
                (
                    f"{obligation.obligated_party} must "
                    f"{obligation.action}{deadline}"
                ),
                obligation.evidence,
                value=obligation.deadline,
            )
        )

    for index, candidate in enumerate(candidates):
        claims.append(
            Claim(
                f"candidate:{index}",
                "candidate",
                f"candidate risk: {candidate.title}",
                (
                    f"Risk: {candidate.title}. "
                    f"{candidate.description}"
                ),
                candidate.evidence,
            )
        )

    return claims


def code_problems(
    claim: Claim,
    lookup: dict[str, str],
) -> list[str]:
    problems: list[str] = []

    for reference in claim.refs:
        if reference.label not in lookup:
            problems.append(
                f"evidence label {reference.label} "
                "is not in the retrieved evidence"
            )

        elif (
            not norm(reference.quote)
            or norm(reference.quote) not in lookup[reference.label]
        ):
            problems.append(
                f"quote for {reference.label} "
                "was not found in that evidence"
            )

    quotes = " ".join(
        reference.quote
        for reference in claim.refs
    )

    if claim.value:
        missing = (
            numbers_in(claim.value)
            - numbers_in(quotes)
        )

        if missing:
            problems.append(
                "number(s) in the value are not in its quote: "
                + ", ".join(
                    f"{number:g}"
                    for number in sorted(missing)
                )
            )

    if claim.name and norm(claim.name) not in norm(quotes):
        problems.append("name is not in its quote")

    return problems


def _diff(
    expected: dict,
    actual: dict,
) -> list[str]:
    return sorted(
        key
        for key in expected.keys() | actual.keys()
        if expected.get(key) != actual.get(key)
    )


def _recompute(
    data: VerificationInput,
) -> tuple[
    list[VerificationIssue],
    list,
    list,
]:
    """Re-run deterministic engines and compare their results."""

    issues: list[VerificationIssue] = []
    compliance_rules: list = []
    risk_rules: list = []

    if data.compliance is not None:
        if data.compliance_rules is not None:
            compliance_rules = data.compliance_rules
        else:
            if not legacy_rule_fallback_allowed():
                raise RuntimeError(
                    "Governed compliance rules are required for verification"
                )

            compliance_rules = load_rules()

        expected = {
            finding.rule_id: finding.status
            for finding in evaluate(
                data.analysis,
                compliance_rules,
            )
        }

        actual = {
            finding.rule_id: finding.status
            for finding in data.compliance.findings
        }

        bad = _diff(expected, actual)

        if bad:
            issues.append(
                VerificationIssue(
                    code="compliance_mismatch",
                    severity="error",
                    detail=(
                        "Compliance statuses differ from a fresh "
                        "evaluation for: "
                        + ", ".join(bad)
                    ),
                )
            )

    if data.risk is not None:
        if data.risk_rules is not None:
            risk_rules = data.risk_rules
        else:
            if not legacy_rule_fallback_allowed():
                raise RuntimeError(
                    "Governed risk rules are required for verification"
                )

            risk_rules = load_risk_rules()

        findings = evaluate_risks(
            data.analysis,
            risk_rules,
        )

        expected = {
            finding.rule_id: finding.outcome
            for finding in findings
        }

        actual = {
            finding.rule_id: finding.outcome
            for finding in data.risk.findings
        }

        bad = _diff(expected, actual)

        if score_risks(findings) != data.risk.score:
            bad.append("score")

        if bad:
            issues.append(
                VerificationIssue(
                    code="risk_mismatch",
                    severity="error",
                    detail=(
                        "Risk results differ from a fresh "
                        "evaluation for: "
                        + ", ".join(bad)
                    ),
                )
            )

    return issues, compliance_rules, risk_rules


def _warning(
    code: str,
    detail: str,
) -> VerificationIssue:
    return VerificationIssue(
        code=code,
        severity="warning",
        detail=detail,
    )


def _coverage(
    data: VerificationInput,
    claims: list[Claim],
) -> list[VerificationIssue]:
    issues: list[VerificationIssue] = []

    if not data.context.evidence:
        issues.append(
            _warning(
                "no_evidence",
                "No evidence was retrieved, so nothing can be confirmed",
            )
        )

    if data.context.truncated or data.analysis.context_truncated:
        issues.append(
            _warning(
                "context_truncated",
                "Some retrieved evidence was cut to fit the size budget",
            )
        )

    dropped = (
        data.analysis.dropped_unverified
        + (
            data.risk.candidates_dropped
            if data.risk
            else 0
        )
    )

    if dropped:
        issues.append(
            _warning(
                "items_dropped_earlier",
                (
                    f"{dropped} item(s) were already dropped earlier "
                    "because their quotes were not found"
                ),
            )
        )

    if data.compliance is not None:
        unresolved = {
            status: count
            for status, count in data.compliance.status_counts.items()
            if status in ("not_found", "needs_review") and count
        }

        if unresolved:
            issues.append(
                _warning(
                    "compliance_unresolved",
                    (
                        "Compliance rules not fully resolved: "
                        f"{unresolved}"
                    ),
                )
            )

    if data.risk is not None and not data.risk.score.complete:
        issues.append(
            _warning(
                "risk_coverage_incomplete",
                (
                    f"Only {data.risk.score.coverage:.0%} of risk "
                    "rules could be assessed, so the level is a lower bound"
                ),
            )
        )

    if not claims:
        issues.append(
            _warning(
                "nothing_to_verify",
                "The analysis contains no extracted items",
            )
        )

    return issues


class VerificationAgent(
    BaseAgent[VerificationInput, "VerificationReport"]
):
    name = "verification"
    description = (
        "Quality gate: rechecks quotes, values, engine results "
        "and evidence support"
    )
    input_schema = VerificationInput
    output_schema = VerificationReport

    async def execute(
        self,
        data: VerificationInput,
    ) -> VerificationReport:
        lookup = {
            evidence.label: norm(evidence.text)
            for evidence in data.context.evidence
        }

        candidates = (
            data.risk.candidates
            if data.risk
            else []
        )

        claims = build_claims(
            data.analysis,
            candidates,
        )

        problems = {
            claim.item_id: code_problems(claim, lookup)
            for claim in claims
        }

        issues, compliance_rules, risk_rules = _recompute(data)
        issues += _coverage(data, claims)

        # One batched semantic call, only for items
        # that passed every code check.
        semantic: dict[str, SemanticVerdict] = {}
        semantic_checked = False
        semantic_failed = False

        to_check = [
            claim
            for claim in claims
            if not problems[claim.item_id]
        ]

        if data.include_semantic and to_check:
            try:
                draft = await self.ask_structured(
                    build_messages(
                        [
                            {
                                "item_id": claim.item_id,
                                "kind": claim.kind,
                                "claim": claim.claim,
                                "quotes": [
                                    reference.quote
                                    for reference in claim.refs
                                ],
                            }
                            for claim in to_check
                        ]
                    ),
                    SemanticDraft,
                    max_tokens=MAX_OUTPUT_TOKENS,
                )

                allowed = {
                    claim.item_id
                    for claim in to_check
                }

                for verdict in draft.verdicts:
                    # Keep the WORST verdict if the model repeats an item.
                    if (
                        verdict.item_id in allowed
                        and (
                            verdict.item_id not in semantic
                            or _RANK[verdict.verdict]
                            > _RANK[semantic[verdict.item_id].verdict]
                        )
                    ):
                        semantic[verdict.item_id] = verdict

                semantic_checked = True

            except Exception as exc:
                semantic_failed = True

                logger.error(
                    "Verification semantic check failed: %s",
                    type(exc).__name__,
                )

                issues.append(
                    _warning(
                        "semantic_check_failed",
                        (
                            "The semantic check could not run "
                            f"({type(exc).__name__}); "
                            "only code checks were applied"
                        ),
                    )
                )

        elif not data.include_semantic and claims:
            issues.append(
                _warning(
                    "semantic_check_skipped",
                    "Semantic check was turned off; only code checks were applied",
                )
            )

        items: list[ItemVerification] = []

        for claim in claims:
            reasons = problems[claim.item_id]

            if reasons:
                verdict = "failed_check"

            elif semantic_checked:
                semantic_verdict = semantic.get(claim.item_id)

                if semantic_verdict is None:
                    verdict = "unclear"
                    reasons = ["Not assessed by the semantic check"]

                elif semantic_verdict.verdict == "supported":
                    verdict = "verified"

                else:
                    verdict = semantic_verdict.verdict
                    reasons = [semantic_verdict.reason]

            elif semantic_failed:
                verdict = "unclear"
                reasons = [
                    "Semantic verification unavailable; "
                    "only deterministic evidence checks completed."
                ]

            else:
                verdict = "verified"

            items.append(
                ItemVerification(
                    item_id=claim.item_id,
                    kind=claim.kind,
                    label=claim.label,
                    verdict=verdict,
                    reasons=reasons,
                )
            )

        withheld = [
            item.item_id
            for item in items
            if item.verdict != "verified"
        ]

        bad_fields = {
            claim.field
            for claim, item in zip(claims, items)
            if claim.field and item.verdict != "verified"
        }

        verified_types = {
            claim.clause_type
            for claim, item in zip(claims, items)
            if claim.clause_type and item.verdict == "verified"
        }

        # A clause type is withheld only if no verified
        # clause of that type remains.
        bad_types = {
            claim.clause_type
            for claim, item in zip(claims, items)
            if claim.clause_type and item.verdict != "verified"
        } - verified_types

        def hit(rule) -> bool:
            return (
                rule.field is not None
                and rule.field in bad_fields
            ) or (
                rule.clause_type is not None
                and rule.clause_type in bad_types
            )

        withheld_findings = (
            [
                f"compliance:{rule.id}"
                for rule in compliance_rules
                if hit(rule)
            ]
            + [
                f"risk:{rule.id}"
                for rule in risk_rules
                if hit(rule)
            ]
        )

        counts = dict(
            Counter(
                item.verdict
                for item in items
            )
        )

        if (
            any(issue.severity == "error" for issue in issues)
            or (
                items
                and counts.get("verified", 0) == 0
            )
        ):
            result = "fail"

        elif withheld or issues:
            result = "pass_with_warnings"

        else:
            result = "pass"

        logger.info(
            "Verification result=%s items=%d withheld=%d issues=%d",
            result,
            len(items),
            len(withheld),
            len(issues),
        )

        return VerificationReport(
            document_id=data.document_id,
            result=result,
            items=items,
            withheld_item_ids=withheld,
            withheld_finding_ids=withheld_findings,
            issues=issues,
            semantic_checked=semantic_checked,
            counts=counts,
        )