
"""Evidence-grounded, multi-stage contract extraction agent."""

import asyncio
import logging
import time

from typing import TypeVar

from pydantic import BaseModel

from app.agents.base_agent import BaseAgent

from app.agents.contract.completeness import (
    build_completeness,
)

from app.agents.contract.prompts import build_messages

from app.agents.contract.schemas import (
    ContractAnalysis,
    ContractAnalysisInput,
    ContractExtraction,
    ContractFactsExtraction,
    ContractClausesExtraction,
    ContractObligationsExtraction,
    EvidenceRef,
    TARGET_QUOTE_LENGTH,
)

from app.agents.contract.stage_recovery import (
    StageName,
    StageOutcome,
    ExtractionUnavailableError,
    merge_completed_outputs,
    recover_stage,
    require_usable_extraction,
)

from app.agents.contract.token_budget import (
    resolve_contract_budgets,
)

from app.llm.token_manager import estimate_tokens

from app.schemas.document import BuiltContext

from app.utils.text_utils import (
    norm,
    strict_refs,
    supports_numbers,
)


logger = logging.getLogger(__name__)


# Retained for compatibility with existing imports.
FACTS_MAX_TOKENS = 1200
CLAUSES_MAX_TOKENS = 1800
OBLIGATIONS_MAX_TOKENS = 1600


# Do not enable until downstream rule evaluation,
# summary generation and release controls support
# incomplete extraction explicitly.
PARTIAL_EXTRACTION_ENABLED = False


FACT_FIELDS = (
    "effective_date",
    "term_or_expiry",
    "termination_notice",
    "breach_cure_period",
    "non_renewal_notice",
    "payment_terms",
    "governing_law",
)


SchemaT = TypeVar(
    "SchemaT",
    bound=BaseModel,
)


def _evidence_lookup(
    context: BuiltContext,
) -> dict[str, str]:
    """Build an unambiguous normalized evidence lookup."""

    lookup: dict[str, str] = {}

    for evidence in context.evidence:

        if evidence.label in lookup:
            raise ValueError(
                "Duplicate evidence label"
            )

        lookup[evidence.label] = norm(
            evidence.text
        )

    return lookup


def _unique_refs(
    refs: list[EvidenceRef],
) -> list[EvidenceRef]:
    """Remove duplicate references without changing order."""

    seen: set[tuple[str, str]] = set()

    result: list[EvidenceRef] = []

    for ref in refs:

        key = (
            ref.label,
            norm(ref.quote),
        )

        if key in seen:
            continue

        seen.add(key)

        result.append(ref)

    return result


def _quotes(
    refs: list[EvidenceRef],
) -> str:
    """Combine evidence quotations for lexical checks."""

    return " ".join(
        ref.quote
        for ref in refs
    )


def _supports_numbers(
    value: str | None,
    refs: list[EvidenceRef],
) -> bool:
    """Require numerical values in grounded evidence."""

    return supports_numbers(
        value,
        _quotes(refs),
    )


def _supports_name(
    name: str,
    refs: list[EvidenceRef],
) -> bool:
    """Require the extracted party name in its evidence."""

    normalized = norm(name)

    return bool(
        normalized
        and normalized in norm(
            _quotes(refs)
        )
    )


def _reference_key(
    refs: list[EvidenceRef],
) -> tuple[tuple[str, str], ...]:
    """Return stable evidence identity."""

    return tuple(
        sorted(
            (
                ref.label,
                norm(ref.quote),
            )
            for ref in refs
        )
    )


def _ground(
    extraction: ContractExtraction,
    context: BuiltContext,
    *,
    evidence_lookup: dict[str, str] | None = None,
) -> tuple[ContractExtraction, int]:
    """Validate complete evidence groups before analysis.

    A finding is rejected if any of its evidence references
    fails grounding. Long quotations are checked intact.

    These deterministic checks do not replace semantic
    verification or independent legal interpretation.
    """

    lookup = (
        evidence_lookup
        if evidence_lookup is not None
        else _evidence_lookup(context)
    )

    dropped = 0
    duplicate_count = 0
    long_quotes_grounded = 0

    rejection_counts = {
        "invalid_evidence_group": 0,
        "unsupported_number": 0,
        "unsupported_party": 0,
        "empty_finding": 0,
    }

    def reject(reason: str) -> None:

        nonlocal dropped

        dropped += 1

        rejection_counts[reason] += 1

    def validated_refs(item):

        nonlocal long_quotes_grounded

        refs = strict_refs(
            item.evidence,
            lookup,
        )

        if not refs:
            return []

        refs = _unique_refs(refs)

        long_quotes_grounded += sum(
            len(ref.quote) > TARGET_QUOTE_LENGTH
            for ref in refs
        )

        return refs

    def keep_fact(fact):

        if fact is None:
            return None

        if not fact.value.strip():

            reject("empty_finding")

            return None

        refs = validated_refs(fact)

        if not refs:

            reject("invalid_evidence_group")

            return None

        if not _supports_numbers(
            fact.value,
            refs,
        ):

            reject("unsupported_number")

            return None

        return fact.model_copy(
            update={"evidence": refs}
        )

    def keep_parties(items):

        nonlocal duplicate_count

        kept = []

        seen = set()

        for party in items:

            if not party.name.strip():

                reject("empty_finding")

                continue

            refs = validated_refs(party)

            if not refs:

                reject("invalid_evidence_group")

                continue

            if not _supports_name(
                party.name,
                refs,
            ):

                reject("unsupported_party")

                continue

            key = (
                norm(party.name),
                norm(party.role or ""),
                _reference_key(refs),
            )

            if key in seen:

                duplicate_count += 1

                continue

            seen.add(key)

            kept.append(
                party.model_copy(
                    update={"evidence": refs}
                )
            )

        return kept

    def keep_clauses(items):

        nonlocal duplicate_count

        kept = []

        seen = set()

        for clause in items:

            if not clause.summary.strip():

                reject("empty_finding")

                continue

            refs = validated_refs(clause)

            if not refs:

                reject("invalid_evidence_group")

                continue

            if not _supports_numbers(
                clause.summary,
                refs,
            ):

                reject("unsupported_number")

                continue

            key = (
                clause.clause_type,
                norm(clause.summary),
                _reference_key(refs),
            )

            if key in seen:

                duplicate_count += 1

                continue

            seen.add(key)

            kept.append(
                clause.model_copy(
                    update={"evidence": refs}
                )
            )

        return kept

    def keep_obligations(items):

        nonlocal duplicate_count

        kept = []

        seen = set()

        for obligation in items:

            if (
                not obligation.obligated_party.strip()
                or not obligation.action.strip()
            ):

                reject("empty_finding")

                continue

            refs = validated_refs(obligation)

            if not refs:

                reject("invalid_evidence_group")

                continue

            if not _supports_numbers(
                obligation.deadline,
                refs,
            ):

                reject("unsupported_number")

                continue

            if not _supports_numbers(
                obligation.action,
                refs,
            ):

                reject("unsupported_number")

                continue

            key = (
                norm(obligation.obligated_party),
                norm(obligation.action),
                norm(obligation.deadline or ""),
                _reference_key(refs),
            )

            if key in seen:

                duplicate_count += 1

                continue

            seen.add(key)

            kept.append(
                obligation.model_copy(
                    update={"evidence": refs}
                )
            )

        return kept

    updates = {
        field: keep_fact(
            getattr(extraction, field)
        )
        for field in FACT_FIELDS
    }

    updates.update(
        {
            "parties": keep_parties(
                extraction.parties
            ),
            "clauses": keep_clauses(
                extraction.clauses
            ),
            "obligations": keep_obligations(
                extraction.obligations
            ),
        }
    )

    grounded = extraction.model_copy(
        update=updates
    )

    logger.info(
        "Contract grounding completed: "
        "parties=%d facts=%d clauses=%d "
        "obligations=%d rejected=%d "
        "duplicates_removed=%d "
        "long_quotes_grounded=%d "
        "rejection_counts=%s",
        len(grounded.parties),
        sum(
            getattr(grounded, field) is not None
            for field in FACT_FIELDS
        ),
        len(grounded.clauses),
        len(grounded.obligations),
        dropped,
        duplicate_count,
        long_quotes_grounded,
        rejection_counts,
    )

    return grounded, dropped


class ContractAgent(
    BaseAgent[
        ContractAnalysisInput,
        ContractAnalysis,
    ]
):
    """Extract and ground contractual information."""

    name = "contract"

    description = (
        "Extracts contractual facts, parties, clauses "
        "and obligations from document evidence"
    )

    input_schema = ContractAnalysisInput

    output_schema = ContractAnalysis

    async def _extract_stage(
        self,
        stage: str,
        data: ContractAnalysisInput,
        schema: type[SchemaT],
        max_tokens: int,
    ) -> SchemaT:
        """Execute one structured extraction stage."""

        started = time.perf_counter()

        logger.info(
            "Contract extraction started: "
            "stage=%s context_chars=%d "
            "estimated_context_tokens=%d "
            "output_token_limit=%d",
            stage,
            len(data.context.text),
            estimate_tokens(data.context.text),
            max_tokens,
        )

        try:

            messages = build_messages(
                data.context.text,
                data.focus,
                section=stage,
            )

            result = await self.ask_structured(
                messages,
                schema,
                max_tokens=max_tokens,
            )

            if not isinstance(result, schema):

                raise TypeError(
                    "Unexpected extraction output schema"
                )

        except asyncio.CancelledError:

            logger.info(
                "Contract extraction cancelled: "
                "stage=%s duration_ms=%d",
                stage,
                int(
                    (
                        time.perf_counter()
                        - started
                    ) * 1000
                ),
            )

            raise

        except Exception as exc:

            logger.error(
                "Contract extraction failed: "
                "stage=%s error_type=%s "
                "duration_ms=%d output_token_limit=%d",
                stage,
                type(exc).__name__,
                int(
                    (
                        time.perf_counter()
                        - started
                    ) * 1000
                ),
                max_tokens,
            )

            raise

        logger.info(
            "Contract extraction completed: "
            "stage=%s duration_ms=%d "
            "context_chars=%d output_token_limit=%d",
            stage,
            int(
                (
                    time.perf_counter()
                    - started
                ) * 1000
            ),
            len(data.context.text),
            max_tokens,
        )

        return result

    async def _execute_stage(
        self,
        stage: StageName,
        data: ContractAnalysisInput,
        schema: type[SchemaT],
        max_tokens: int,
    ) -> StageOutcome[SchemaT]:
        """Execute a stage and capture recoverable failures."""

        return await recover_stage(
            stage=stage,
            schema=schema,
            operation=lambda: self._extract_stage(
                stage,
                data,
                schema,
                max_tokens,
            ),
        )

    async def _execute_stages(
        self,
        data: ContractAnalysisInput,
        budgets: dict[str, int],
    ) -> list[StageOutcome]:
        """Run independent extraction stages concurrently.

        Structured-output failures become stage outcomes.
        Unexpected failures cancel sibling tasks and
        propagate through TaskGroup.
        """

        async with asyncio.TaskGroup() as group:

            facts_task = group.create_task(
                self._execute_stage(
                    "facts",
                    data,
                    ContractFactsExtraction,
                    budgets["facts"],
                ),
                name="contract:facts",
            )

            clauses_task = group.create_task(
                self._execute_stage(
                    "clauses",
                    data,
                    ContractClausesExtraction,
                    budgets["clauses"],
                ),
                name="contract:clauses",
            )

            obligations_task = group.create_task(
                self._execute_stage(
                    "obligations",
                    data,
                    ContractObligationsExtraction,
                    budgets["obligations"],
                ),
                name="contract:obligations",
            )

        return [
            facts_task.result(),
            clauses_task.result(),
            obligations_task.result(),
        ]

    @staticmethod
    def _validate_stage_outcomes(
        outcomes: list[StageOutcome],
    ) -> None:
        """Enforce the current extraction release policy."""

        require_usable_extraction(outcomes)

        failed_stages = [
            outcome.stage
            for outcome in outcomes
            if not outcome.completed
        ]

        if not failed_stages:
            return

        logger.warning(
            "Contract extraction incomplete: "
            "failed_stages=%s "
            "partial_extraction_enabled=%s",
            failed_stages,
            PARTIAL_EXTRACTION_ENABLED,
        )

        if not PARTIAL_EXTRACTION_ENABLED:

            raise ExtractionUnavailableError(
                "Required contract extraction stages "
                "did not complete"
            )

    async def execute(
        self,
        data: ContractAnalysisInput,
    ) -> ContractAnalysis:
        """Execute grounded contract extraction."""

        started = time.perf_counter()

        # Validate document identity before any LLM call.
        for evidence in data.context.evidence:

            if evidence.document_id != data.document_id:

                raise ValueError(
                    "Contract evidence document mismatch"
                )

        lookup = _evidence_lookup(
            data.context
        )

        if not lookup:

            logger.warning(
                "Contract extraction unavailable: "
                "no evidence available"
            )

            raise ExtractionUnavailableError(
                "No document evidence available"
            )

        if not data.context.text.strip():

            raise ValueError(
                "Contract evidence context is empty"
            )

        budgets = resolve_contract_budgets(
            data.context.text
        )

        logger.info(
            "Contract extraction plan: "
            "evidence_count=%d context_chars=%d "
            "estimated_context_tokens=%d "
            "context_truncated=%s "
            "facts_budget=%d clauses_budget=%d "
            "obligations_budget=%d "
            "total_output_budget=%d",
            len(lookup),
            len(data.context.text),
            estimate_tokens(data.context.text),
            data.context.truncated,
            budgets["facts"],
            budgets["clauses"],
            budgets["obligations"],
            sum(budgets.values()),
        )

        outcomes = await self._execute_stages(
            data,
            budgets,
        )

        self._validate_stage_outcomes(
            outcomes
        )

        merged = merge_completed_outputs(
            outcomes
        )

        extraction = ContractExtraction.model_validate(
            merged
        )

        # Preserve existing clause-focus behaviour.
        if data.focus:

            allowed = set(data.focus)

            extraction = extraction.model_copy(
                update={
                    "clauses": [
                        clause
                        for clause in extraction.clauses
                        if clause.clause_type in allowed
                    ]
                }
            )

        grounded, dropped = _ground(
            extraction,
            data.context,
            evidence_lookup=lookup,
        )

        if dropped:

            logger.warning(
                "Contract agent dropped "
                "%d unsupported findings",
                dropped,
            )

        completeness = build_completeness(
            outcomes,
            context_truncated=data.context.truncated,
            dropped_unverified=dropped,
            evidence_count=len(lookup),
        )

        result = ContractAnalysis(
            **grounded.model_dump(),
            document_id=data.document_id,
            evidence_labels=list(lookup),
            context_truncated=data.context.truncated,
            dropped_unverified=dropped,
            completeness=completeness,
        )

        logger.info(
            "Contract analysis extraction completed: "
            "duration_ms=%d evidence_count=%d "
            "parties=%d facts=%d clauses=%d "
            "obligations=%d dropped_unverified=%d "
            "context_truncated=%s "
            "extraction_status=%s "
            "completed_stages=%s "
            "incomplete_stages=%s "
            "stage_coverage=%.3f "
            "requires_extraction_review=%s",
            int(
                (
                    time.perf_counter()
                    - started
                ) * 1000
            ),
            len(lookup),
            len(grounded.parties),
            sum(
                getattr(grounded, field) is not None
                for field in FACT_FIELDS
            ),
            len(grounded.clauses),
            len(grounded.obligations),
            dropped,
            data.context.truncated,
            completeness.status,
            completeness.completed_stages,
            completeness.incomplete_stages,
            completeness.stage_coverage,
            result.requires_extraction_review,
        )

        return result
