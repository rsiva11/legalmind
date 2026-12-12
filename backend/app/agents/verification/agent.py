"""Token-aware, fail-closed contractual evidence verification."""

from __future__ import annotations

import asyncio
import logging

from collections import Counter
from dataclasses import dataclass

from app.agents.base_agent import BaseAgent
from app.agents.contract.schemas import (
    ContractAnalysis,
    EvidenceRef,
)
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
from app.business_logic.compliance_rules import (
    evaluate,
    load_rules,
)
from app.business_logic.risk_rules import (
    evaluate_risks,
    load_risk_rules,
)
from app.business_logic.scoring_engine import score_risks
from app.llm.groq_client import get_limiter
from app.llm.structured_output import _with_schema_instruction
from app.llm.token_manager import (
    TokenBudgetExceeded,
    estimate_tokens,
    get_tracker,
)
from app.rule_governance.fallback import (
    legacy_rule_fallback_allowed,
)
from app.utils.text_utils import (
    norm,
    supports_numbers,
)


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
MAX_BATCH_ITEMS = 12

MIN_BATCH_OUTPUT_TOKENS = 512
OUTPUT_TOKENS_PER_ITEM = 140
OUTPUT_TOKEN_OVERHEAD = 192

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


@dataclass(frozen=True)
class SemanticBatch:

    claims: tuple[Claim, ...]
    messages: list[dict[str, str]]
    output_tokens: int
    estimated_tokens: int


@dataclass
class SemanticExecution:

    verdicts: dict[str, SemanticVerdict]
    issues: list[VerificationIssue]

    attempted_batches: int = 0
    completed_batches: int = 0
    failed_batches: int = 0
    skipped_items: int = 0

    @property
    def checked(self) -> bool:

        return bool(self.verdicts)


def build_claims(
    analysis: ContractAnalysis,
    candidates: list[CandidateRisk],
) -> list[Claim]:

    claims: list[Claim] = []

    for field in FACT_FIELDS:

        fact = getattr(analysis, field)

        if fact is None:
            continue

        claims.append(
            Claim(
                item_id=f"fact:{field}",
                kind="fact",
                label=f"{field}: {fact.value}",
                claim=(
                    f"The contract states that "
                    f"{field.replace('_', ' ')} "
                    f"is: {fact.value}"
                ),
                refs=fact.evidence,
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
                item_id=f"party:{index}",
                kind="party",
                label=f"party: {party.name}",
                claim=(
                    f"{party.name}{role} is a "
                    "party to the contract"
                ),
                refs=party.evidence,
                name=party.name,
            )
        )

    for index, clause in enumerate(analysis.clauses):

        claims.append(
            Claim(
                item_id=f"clause:{index}",
                kind="clause",
                label=f"{clause.clause_type} clause",
                claim=(
                    f"The contract contains a "
                    f"{clause.clause_type} clause: "
                    f"{clause.summary}"
                ),
                refs=clause.evidence,
                value=clause.summary,
                clause_type=clause.clause_type,
            )
        )

    for index, obligation in enumerate(
        analysis.obligations
    ):

        deadline = (
            f", deadline: {obligation.deadline}"
            if obligation.deadline
            else ""
        )

        claims.append(
            Claim(
                item_id=f"obligation:{index}",
                kind="obligation",
                label=(
                    "obligation of "
                    f"{obligation.obligated_party}"
                ),
                claim=(
                    f"{obligation.obligated_party} "
                    f"must {obligation.action}"
                    f"{deadline}"
                ),
                refs=obligation.evidence,
                value=(
                    f"{obligation.action} "
                    f"{obligation.deadline or ''}"
                ),
            )
        )

    for index, candidate in enumerate(candidates):

        claims.append(
            Claim(
                item_id=f"candidate:{index}",
                kind="candidate",
                label=f"candidate risk: {candidate.title}",
                claim=(
                    f"Risk: {candidate.title}. "
                    f"{candidate.description}"
                ),
                refs=candidate.evidence,
                value=(
                    f"{candidate.title} "
                    f"{candidate.description}"
                ),
            )
        )

    return claims


def code_problems(
    claim: Claim,
    lookup: dict[str, str],
) -> list[str]:

    problems: list[str] = []

    if not claim.refs:

        return [
            "No supporting evidence was supplied"
        ]

    if not claim.claim.strip():

        problems.append(
            "The contractual claim is empty"
        )

    for reference in claim.refs:

        source = lookup.get(reference.label)

        if source is None:

            problems.append(
                f"Evidence label {reference.label} "
                "is not in the retrieved evidence"
            )

            continue

        quote = norm(reference.quote)

        if not quote or quote not in source:

            problems.append(
                f"Quote for {reference.label} "
                "was not found in that evidence"
            )

    quotes = " ".join(
        reference.quote
        for reference in claim.refs
    )

    if (
        claim.value
        and not supports_numbers(
            claim.value,
            quotes,
        )
    ):

        problems.append(
            "One or more numerical values are not "
            "supported by the supplied quotations"
        )

    if (
        claim.name
        and norm(claim.name) not in norm(quotes)
    ):

        problems.append(
            "The party name is not supported "
            "by the supplied quotations"
        )

    return problems


def _warning(
    code: str,
    detail: str,
) -> VerificationIssue:

    return VerificationIssue(
        code=code,
        severity="warning",
        detail=detail,
    )


def _error(
    code: str,
    detail: str,
) -> VerificationIssue:

    return VerificationIssue(
        code=code,
        severity="error",
        detail=detail,
    )


def _validate_input(
    data: VerificationInput,
) -> dict[str, str]:
    """Reject conflicting document or evidence identities."""

    if data.analysis.document_id != data.document_id:

        raise ValueError(
            "Verification analysis document mismatch"
        )

    for report in (
        data.compliance,
        data.risk,
    ):

        if (
            report is not None
            and report.document_id != data.document_id
        ):

            raise ValueError(
                "Verification report document mismatch"
            )

    lookup: dict[str, str] = {}

    for evidence in data.context.evidence:

        if evidence.document_id != data.document_id:

            raise ValueError(
                "Verification evidence document mismatch"
            )

        if evidence.label in lookup:

            raise ValueError(
                "Duplicate verification evidence label"
            )

        lookup[evidence.label] = norm(
            evidence.text
        )

    return lookup


def _diff(
    expected: dict,
    actual: dict,
) -> list[str]:

    return sorted(
        key
        for key in expected.keys() | actual.keys()
        if expected.get(key) != actual.get(key)
    )


def _validate_rule_ids(
    rules,
) -> None:

    identifiers = [
        rule.id
        for rule in rules
    ]

    if not identifiers:

        raise ValueError(
            "Verification requires configured rules"
        )

    if len(identifiers) != len(set(identifiers)):

        raise ValueError(
            "Duplicate verification rule identifiers"
        )


def _validate_finding_ids(
    findings,
) -> bool:

    identifiers = [
        finding.rule_id
        for finding in findings
    ]

    return (
        len(identifiers)
        == len(set(identifiers))
    )


def _recompute(
    data: VerificationInput,
) -> tuple[
    list[VerificationIssue],
    list,
    list,
]:

    issues: list[VerificationIssue] = []

    compliance_rules = []
    risk_rules = []

    if data.compliance is not None:

        if data.compliance_rules is not None:

            compliance_rules = data.compliance_rules

        else:

            if not legacy_rule_fallback_allowed():

                raise RuntimeError(
                    "Governed compliance rules are required"
                )

            compliance_rules = load_rules()

        _validate_rule_ids(
            compliance_rules
        )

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

        bad = _diff(
            expected,
            actual,
        )

        if not _validate_finding_ids(
            data.compliance.findings
        ):

            bad.append("duplicate_findings")

        if (
            data.compliance.rules_evaluated
            != len(compliance_rules)
        ):

            bad.append("rule_count")

        actual_counts = dict(
            Counter(
                finding.status
                for finding in data.compliance.findings
            )
        )

        if actual_counts != data.compliance.status_counts:

            bad.append("status_counts")

        if bad:

            issues.append(
                _error(
                    "compliance_mismatch",
                    (
                        "Compliance results differ from "
                        "the governed deterministic evaluation"
                    ),
                )
            )

    if data.risk is not None:

        if data.risk_rules is not None:

            risk_rules = data.risk_rules

        else:

            if not legacy_rule_fallback_allowed():

                raise RuntimeError(
                    "Governed risk rules are required"
                )

            risk_rules = load_risk_rules()

        _validate_rule_ids(
            risk_rules
        )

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

        bad = _diff(
            expected,
            actual,
        )

        if not _validate_finding_ids(
            data.risk.findings
        ):

            bad.append("duplicate_findings")

        if (
            data.risk.rules_evaluated
            != len(risk_rules)
        ):

            bad.append("rule_count")

        if score_risks(findings) != data.risk.score:

            bad.append("score")

        if bad:

            issues.append(
                _error(
                    "risk_mismatch",
                    (
                        "Risk results differ from the "
                        "governed deterministic evaluation"
                    ),
                )
            )

    return (
        issues,
        compliance_rules,
        risk_rules,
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
                "No contractual evidence was retrieved",
            )
        )

    if (
        data.context.truncated
        or data.analysis.context_truncated
    ):

        issues.append(
            _warning(
                "context_truncated",
                (
                    "Retrieved contractual evidence "
                    "was truncated"
                ),
            )
        )

    if data.analysis.requires_extraction_review:

        issues.append(
            _warning(
                "extraction_coverage_incomplete",
                (
                    "Contract extraction coverage is "
                    "incomplete or uncertain"
                ),
            )
        )

    dropped = (
        data.analysis.dropped_unverified
        + (
            data.risk.candidates_dropped
            if data.risk is not None
            else 0
        )
    )

    if dropped:

        issues.append(
            _warning(
                "items_dropped_earlier",
                (
                    f"{dropped} finding(s) were excluded "
                    "during earlier evidence checks"
                ),
            )
        )

    if data.compliance is not None:

        unresolved = sum(
            finding.status in {
                "not_found",
                "needs_review",
            }
            for finding in data.compliance.findings
        )

        if unresolved:

            issues.append(
                _warning(
                    "compliance_unresolved",
                    (
                        f"{unresolved} configured compliance "
                        "check(s) remain unresolved"
                    ),
                )
            )

    if data.risk is not None:

        if not data.risk.score.complete:

            issues.append(
                _warning(
                    "risk_coverage_incomplete",
                    (
                        f"{data.risk.score.coverage:.1%} "
                        "of configured risk rules were assessed"
                    ),
                )
            )

        discovery = (
            data.risk.candidate_discovery_status
        )

        if discovery in {
            "unknown",
            "unavailable",
        }:

            issues.append(
                _warning(
                    "candidate_discovery_unavailable",
                    (
                        "Additional advisory risk discovery "
                        "could not be completed or confirmed. "
                        "Configured rule findings remain separate."
                    ),
                )
            )

        elif discovery == "disabled":

            issues.append(
                _warning(
                    "candidate_discovery_disabled",
                    (
                        "Additional advisory risk discovery "
                        "was not requested"
                    ),
                )
            )

    if not claims:

        issues.append(
            _warning(
                "nothing_to_verify",
                "No extracted contractual items were available",
            )
        )

    return issues


def _output_budget(
    count: int,
) -> int:

    return min(
        MAX_OUTPUT_TOKENS,
        max(
            MIN_BATCH_OUTPUT_TOKENS,
            OUTPUT_TOKEN_OVERHEAD
            + OUTPUT_TOKENS_PER_ITEM * count,
        ),
    )


def _prepare_batch(
    claims: list[Claim],
) -> SemanticBatch:

    payload = [
        {
            "item_id": claim.item_id,
            "kind": claim.kind,
            "claim": claim.claim,
            "quotes": [
                reference.quote
                for reference in claim.refs
            ],
        }
        for claim in claims
    ]

    messages = build_messages(
        payload
    )

    output_tokens = _output_budget(
        len(claims)
    )

    # Use the same schema instruction and estimation
    # method as the actual structured-output client.
    complete_messages = _with_schema_instruction(
        messages,
        SemanticDraft,
    )

    prompt_tokens = sum(
        estimate_tokens(
            message["content"]
        ) + 4
        for message in complete_messages
    )

    return SemanticBatch(
        claims=tuple(claims),
        messages=messages,
        output_tokens=output_tokens,
        estimated_tokens=(
            prompt_tokens
            + output_tokens
        ),
    )


def _available_capacity() -> int | None:
    """Maximum estimated reservation for the next batch."""

    capacities: list[int] = []

    limiter = get_limiter()

    if limiter.limit > 0:

        capacities.append(
            limiter.limit
        )

    tracker = get_tracker()

    if tracker is not None:

        capacities.append(
            tracker.remaining_tokens
        )

    return (
        min(capacities)
        if capacities
        else None
    )


def _next_batch(
    claims: list[Claim],
    offset: int,
    capacity: int | None,
) -> SemanticBatch | None:

    accepted = None

    end = min(
        len(claims),
        offset + MAX_BATCH_ITEMS,
    )

    for index in range(
        offset + 1,
        end + 1,
    ):

        candidate = _prepare_batch(
            claims[offset:index]
        )

        if (
            capacity is not None
            and candidate.estimated_tokens > capacity
        ):

            break

        accepted = candidate

    return accepted


def _merge_verdicts(
    batch: SemanticBatch,
    draft: SemanticDraft,
) -> dict[str, SemanticVerdict]:

    allowed = {
        claim.item_id
        for claim in batch.claims
    }

    result: dict[str, SemanticVerdict] = {}

    for verdict in draft.verdicts:

        if verdict.item_id not in allowed:

            raise ValueError(
                "Unexpected semantic verification item"
            )

        previous = result.get(
            verdict.item_id
        )

        if (
            previous is None
            or _RANK[verdict.verdict]
            > _RANK[previous.verdict]
        ):

            # Repeated verdicts cannot upgrade an item.
            result[verdict.item_id] = verdict

    return result


class VerificationAgent(
    BaseAgent[VerificationInput, VerificationReport]
):

    name = "verification"

    description = (
        "Verifies contractual evidence and governed "
        "rule results using bounded semantic batches"
    )

    input_schema = VerificationInput
    output_schema = VerificationReport

    async def _verify_semantics(
        self,
        claims: list[Claim],
    ) -> SemanticExecution:

        execution = SemanticExecution(
            verdicts={},
            issues=[],
        )

        offset = 0

        # Sequential batching deliberately preserves
        # request-wide budget control and evidence ordering.
        while offset < len(claims):

            capacity = _available_capacity()

            batch = _next_batch(
                claims,
                offset,
                capacity,
            )

            if batch is None:

                execution.skipped_items += 1

                # A long claim must not prevent smaller
                # subsequent claims from being verified.
                offset += 1

                continue

            offset += len(batch.claims)

            execution.attempted_batches += 1

            try:

                draft = await self.ask_structured(
                    batch.messages,
                    SemanticDraft,
                    max_tokens=batch.output_tokens,
                    max_attempts=1,
                )

                verdicts = _merge_verdicts(
                    batch,
                    draft,
                )

            except asyncio.CancelledError:

                raise

            except TokenBudgetExceeded:

                execution.failed_batches += 1

                execution.skipped_items += (
                    len(claims) - offset
                )

                logger.warning(
                    "Semantic verification stopped: "
                    "request token budget exhausted"
                )

                break

            except Exception as exc:

                execution.failed_batches += 1

                logger.warning(
                    "Semantic verification batch failed: "
                    "batch=%d items=%d error_type=%s",
                    execution.attempted_batches,
                    len(batch.claims),
                    type(exc).__name__,
                )

                continue

            execution.completed_batches += 1

            execution.verdicts.update(
                verdicts
            )

        missing = (
            len(claims)
            - len(execution.verdicts)
        )

        if execution.failed_batches:

            execution.issues.append(
                _warning(
                    "semantic_batch_failed",
                    (
                        f"{execution.failed_batches} semantic "
                        "verification batch(es) failed"
                    ),
                )
            )

        if execution.skipped_items:

            execution.issues.append(
                _warning(
                    "semantic_budget_limited",
                    (
                        f"{execution.skipped_items} claim(s) "
                        "could not be scheduled within "
                        "the available token limits"
                    ),
                )
            )

        if missing:

            execution.issues.append(
                _warning(
                    "semantic_coverage_incomplete",
                    (
                        f"{missing} claim(s) did not receive "
                        "a valid semantic verdict and were withheld"
                    ),
                )
            )

        logger.info(
            "Semantic verification completed: "
            "claims=%d verdicts=%d "
            "attempted_batches=%d completed_batches=%d "
            "failed_batches=%d skipped_items=%d",
            len(claims),
            len(execution.verdicts),
            execution.attempted_batches,
            execution.completed_batches,
            execution.failed_batches,
            execution.skipped_items,
        )

        return execution

    async def execute(
        self,
        data: VerificationInput,
    ) -> VerificationReport:

        lookup = _validate_input(
            data
        )

        candidates = (
            data.risk.candidates
            if data.risk is not None
            else []
        )

        claims = build_claims(
            data.analysis,
            candidates,
        )

        problems = {
            claim.item_id: code_problems(
                claim,
                lookup,
            )
            for claim in claims
        }

        (
            issues,
            compliance_rules,
            risk_rules,
        ) = _recompute(data)

        issues.extend(
            _coverage(
                data,
                claims,
            )
        )

        to_check = [
            claim
            for claim in claims
            if not problems[claim.item_id]
        ]

        semantic = SemanticExecution(
            verdicts={},
            issues=[],
        )

        deterministic_failure = any(
            issue.severity == "error"
            for issue in issues
        )

        if deterministic_failure:

            issues.append(
                _warning(
                    "semantic_check_skipped",
                    (
                        "Semantic verification was not run "
                        "because deterministic validation failed"
                    ),
                )
            )

        elif data.include_semantic and to_check:

            semantic = await self._verify_semantics(
                to_check
            )

            issues.extend(
                semantic.issues
            )

        elif not data.include_semantic and claims:

            issues.append(
                _warning(
                    "semantic_check_skipped",
                    (
                        "Semantic verification was disabled. "
                        "Substantive findings cannot be authorized"
                    ),
                )
            )

        items: list[ItemVerification] = []

        for claim in claims:

            reasons = problems[
                claim.item_id
            ]

            if reasons:

                verdict = "failed_check"

            else:

                assessment = semantic.verdicts.get(
                    claim.item_id
                )

                if assessment is None:

                    verdict = "unclear"

                    reasons = [
                        (
                            "No successful semantic verification "
                            "verdict was available"
                        )
                    ]

                elif assessment.verdict == "supported":

                    verdict = "verified"

                    reasons = []

                elif assessment.verdict == "unsupported":

                    verdict = "unsupported"

                    reasons = [
                        (
                            "Semantic assessment found that "
                            "the evidence did not support the claim"
                        )
                    ]

                else:

                    verdict = "unclear"

                    reasons = [
                        (
                            "Semantic assessment could not "
                            "confirm the contractual meaning"
                        )
                    ]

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
            for claim, item in zip(
                claims,
                items,
            )
            if (
                claim.field
                and item.verdict != "verified"
            )
        }

        verified_types = {
            claim.clause_type
            for claim, item in zip(
                claims,
                items,
            )
            if (
                claim.clause_type
                and item.verdict == "verified"
            )
        }

        bad_types = {
            claim.clause_type
            for claim, item in zip(
                claims,
                items,
            )
            if (
                claim.clause_type
                and item.verdict != "verified"
            )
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

        verified_contract_items = sum(
            (
                item.kind != "candidate"
                and item.verdict == "verified"
            )
            for item in items
        )

        # Advisory risks cannot independently authorize
        # a contract analysis without verified contract data.
        if (
            deterministic_failure
            or not semantic.checked
            or verified_contract_items == 0
        ):

            result = "fail"

        elif (
            withheld
            or withheld_findings
            or issues
        ):

            result = "pass_with_warnings"

        else:

            result = "pass"

        logger.info(
            "Verification completed: "
            "result=%s items=%d verified=%d "
            "verified_contract_items=%d withheld=%d "
            "semantic_checked=%s issues=%d",
            result,
            len(items),
            counts.get("verified", 0),
            verified_contract_items,
            len(withheld),
            semantic.checked,
            len(issues),
        )

        return VerificationReport(
            document_id=data.document_id,
            result=result,
            items=items,
            withheld_item_ids=withheld,
            withheld_finding_ids=withheld_findings,
            issues=issues,
            semantic_checked=semantic.checked,
            counts=counts,
        )
