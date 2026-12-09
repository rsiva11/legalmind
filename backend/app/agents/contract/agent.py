import asyncio

"""Evidence-grounded, multi-stage contract extraction agent."""

import logging
import time
from typing import TypeVar

from pydantic import BaseModel

from app.agents.base_agent import BaseAgent
from app.agents.contract.prompts import build_messages
from app.agents.contract.schemas import (
    ContractAnalysis,
    ContractAnalysisInput,
    ContractExtraction,
    ContractFactsExtraction,
    ContractClausesExtraction,
    ContractObligationsExtraction,
    EvidenceRef,
)
from app.schemas.document import BuiltContext
from app.utils.text_utils import (
    good_refs,
    norm,
    numbers_in,
)

logger = logging.getLogger(__name__)

FACTS_MAX_TOKENS = 1200
CLAUSES_MAX_TOKENS = 1800
OBLIGATIONS_MAX_TOKENS = 1600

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
    """Build an unambiguous evidence-label lookup."""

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
    """Remove repeated references without changing their order."""

    seen: set[tuple[str, str]] = set()
    result: list[EvidenceRef] = []

    for ref in refs:
        key = (
            ref.label,
            norm(ref.quote),
        )

        if key not in seen:
            seen.add(key)
            result.append(ref)

    return result


def _quotes(
    refs: list[EvidenceRef],
) -> str:
    return " ".join(
        ref.quote
        for ref in refs
    )


def _supports_numbers(
    value: str | None,
    refs: list[EvidenceRef],
) -> bool:
    """Check numerical support using existing verification semantics."""

    if not value:
        return True

    required = numbers_in(value)
    available = numbers_in(_quotes(refs))

    return required.issubset(available)


def _supports_name(
    name: str,
    refs: list[EvidenceRef],
) -> bool:
    """Require the extracted party name in its cited quotations."""

    normalized = norm(name)

    return bool(
        normalized
        and normalized in norm(_quotes(refs))
    )


def _ground(
    extraction: ContractExtraction,
    context: BuiltContext,
) -> tuple[ContractExtraction, int]:
    """Reject unsupported findings before downstream analysis.

    These checks establish quotation and basic value support.
    They do not replace semantic verification.
    """

    lookup = _evidence_lookup(context)

    dropped = 0

    rejection_counts = {
        "missing_quote": 0,
        "unsupported_number": 0,
        "unsupported_party": 0,
    }

    duplicate_count = 0

    def reject(reason: str) -> None:
        nonlocal dropped

        dropped += 1
        rejection_counts[reason] += 1

    def validated_refs(item):
        return _unique_refs(
            good_refs(
                item.evidence,
                lookup,
            )
        )

    def keep_fact(fact):
        if fact is None:
            return None

        refs = validated_refs(fact)

        if not refs:
            reject("missing_quote")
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
            refs = validated_refs(party)

            if not refs:
                reject("missing_quote")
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
                tuple(
                    sorted(
                        (ref.label, norm(ref.quote))
                        for ref in refs
                    )
                ),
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
            refs = validated_refs(clause)

            if not refs:
                reject("missing_quote")
                continue

            key = (
                clause.clause_type,
                norm(clause.summary),
                tuple(
                    sorted(
                        (ref.label, norm(ref.quote))
                        for ref in refs
                    )
                ),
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
            refs = validated_refs(obligation)

            if not refs:
                reject("missing_quote")
                continue

            if not _supports_numbers(
                obligation.deadline,
                refs,
            ):
                reject("unsupported_number")
                continue

            key = (
                norm(obligation.obligated_party),
                norm(obligation.action),
                norm(obligation.deadline or ""),
                tuple(
                    sorted(
                        (ref.label, norm(ref.quote))
                        for ref in refs
                    )
                ),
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
        "duplicates_removed=%d rejection_counts=%s",
        len(grounded.parties),
        sum(
            getattr(grounded, field) is not None
            for field in FACT_FIELDS
        ),
        len(grounded.clauses),
        len(grounded.obligations),
        dropped,
        duplicate_count,
        rejection_counts,
    )

    return grounded, dropped


class ContractAgent(
    BaseAgent[
        ContractAnalysisInput,
        ContractAnalysis,
    ]
):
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
        """Execute and measure one structured extraction stage."""

        started = time.perf_counter()

        try:
            result = await self.ask_structured(
                build_messages(
                    data.context.text,
                    data.focus,
                    section=stage,
                ),
                schema,
                max_tokens=max_tokens,
            )

            if not isinstance(result, schema):
                raise TypeError(
                    "Unexpected extraction output schema"
                )

        except Exception as exc:
            duration_ms = int(
                (time.perf_counter() - started)
                * 1000
            )

            # Exception messages may contain contract text.
            # Record only the exception type.
            logger.error(
                "Contract extraction failed: "
                "stage=%s error_type=%s duration_ms=%d",
                stage,
                type(exc).__name__,
                duration_ms,
            )

            raise

        duration_ms = int(
            (time.perf_counter() - started)
            * 1000
        )

        logger.info(
            "Contract extraction completed: "
            "stage=%s duration_ms=%d "
            "context_chars=%d output_token_limit=%d",
            stage,
            duration_ms,
            len(data.context.text),
            max_tokens,
        )

        return result

    async def execute(
        self,
        data: ContractAnalysisInput,
    ) -> ContractAnalysis:

        # Validate evidence identity before any LLM call.
        for evidence in data.context.evidence:
            if evidence.document_id != data.document_id:
                raise ValueError(
                    "Contract evidence document mismatch"
                )

        lookup = _evidence_lookup(
            data.context
        )

        base = {
            "document_id": data.document_id,
            "evidence_labels": list(lookup),
            "context_truncated": (
                data.context.truncated
            ),
        }

        if not lookup:
            return ContractAnalysis(**base)

        # Stage 1: Facts and contracting parties.
        async with asyncio.TaskGroup() as group:
            facts_task = group.create_task(
                self._extract_stage('facts', data, ContractFactsExtraction, FACTS_MAX_TOKENS),
                name="contract:facts",
            )
            clauses_task = group.create_task(
                self._extract_stage('clauses', data, ContractClausesExtraction, CLAUSES_MAX_TOKENS),
                name="contract:clauses",
            )
            obligations_task = group.create_task(
                self._extract_stage('obligations', data, ContractObligationsExtraction, OBLIGATIONS_MAX_TOKENS),
                name="contract:obligations",
            )

        facts = facts_task.result()
        clauses = clauses_task.result()
        obligations = obligations_task.result()

        extraction = ContractExtraction(
            **facts.model_dump(),
            **clauses.model_dump(),
            **obligations.model_dump(),
        )

        # Preserve existing clause-focus behavior.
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
        )

        if dropped:
            logger.warning(
                "Contract agent dropped "
                "%d unsupported findings",
                dropped,
            )

        return ContractAnalysis(
            **grounded.model_dump(),
            **base,
            dropped_unverified=dropped,
        )
