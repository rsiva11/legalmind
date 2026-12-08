import logging

from app.agents.base_agent import BaseAgent
from app.agents.contract.prompts import build_messages
from app.agents.contract.schemas import (
    ContractAnalysis,
    ContractAnalysisInput,
    ContractExtraction,
    ContractFactsExtraction,
    ContractClausesExtraction,
    ContractObligationsExtraction,
)
from app.schemas.document import BuiltContext
from app.utils.text_utils import good_refs as _good_refs, norm as _norm

logger = logging.getLogger(__name__)

FACTS_MAX_TOKENS = 1200
CLAUSES_MAX_TOKENS = 1800
OBLIGATIONS_MAX_TOKENS = 1600


def _ground(
    extraction: ContractExtraction,
    context: BuiltContext,
) -> tuple[ContractExtraction, int]:

    lookup = {
        evidence.label: _norm(evidence.text)
        for evidence in context.evidence
    }

    dropped = 0

    def keep_fact(fact):
        nonlocal dropped

        if fact is None:
            return None

        refs = _good_refs(fact.evidence, lookup)

        if not refs:
            dropped += 1
            return None

        return fact.model_copy(update={"evidence": refs})

    def keep_items(items):
        nonlocal dropped

        kept = []

        for item in items:
            refs = _good_refs(item.evidence, lookup)

            if refs:
                kept.append(
                    item.model_copy(update={"evidence": refs})
                )
            else:
                dropped += 1

        return kept

    grounded = extraction.model_copy(
        update={
            "parties": keep_items(extraction.parties),
            "effective_date": keep_fact(extraction.effective_date),
            "term_or_expiry": keep_fact(extraction.term_or_expiry),
            "termination_notice": keep_fact(extraction.termination_notice),
            "breach_cure_period": keep_fact(extraction.breach_cure_period),
            "non_renewal_notice": keep_fact(extraction.non_renewal_notice),
            "payment_terms": keep_fact(extraction.payment_terms),
            "governing_law": keep_fact(extraction.governing_law),
            "clauses": keep_items(extraction.clauses),
            "obligations": keep_items(extraction.obligations),
        }
    )

    return grounded, dropped


class ContractAgent(
    BaseAgent[ContractAnalysisInput, ContractAnalysis]
):
    name = "contract"

    description = (
        "Extracts contractual facts, parties, clauses, "
        "and obligations from verified document evidence"
    )

    input_schema = ContractAnalysisInput
    output_schema = ContractAnalysis

    async def execute(
        self,
        data: ContractAnalysisInput,
    ) -> ContractAnalysis:

        labels = [
            evidence.label
            for evidence in data.context.evidence
        ]

        base = {
            "document_id": data.document_id,
            "evidence_labels": labels,
            "context_truncated": data.context.truncated,
        }

        if not labels:
            return ContractAnalysis(**base)

        # Stage 1: Facts and parties.
        try:
            facts = await self.ask_structured(
                build_messages(
                    data.context.text,
                    data.focus,
                    section="facts",
                ),
                ContractFactsExtraction,
                max_tokens=FACTS_MAX_TOKENS,
            )
        except Exception:
            logger.exception(
                "Contract extraction failed at stage=facts"
            )
            raise

        # Stage 2: Contractual clauses.
        clauses = await self.ask_structured(
            build_messages(
                data.context.text,
                data.focus,
                section="clauses",
            ),
            ContractClausesExtraction,
            max_tokens=CLAUSES_MAX_TOKENS,
        )

        # Stage 3: Explicit obligations.
        obligations = await self.ask_structured(
            build_messages(
                data.context.text,
                data.focus,
                section="obligations",
            ),
            ContractObligationsExtraction,
            max_tokens=OBLIGATIONS_MAX_TOKENS,
        )

        # Merge into the existing extraction schema.
        extraction = ContractExtraction(
            **facts.model_dump(),
            **clauses.model_dump(),
            **obligations.model_dump(),
        )

        # Preserve the existing focus filtering behavior.
        if data.focus:
            extraction = extraction.model_copy(
                update={
                    "clauses": [
                        clause
                        for clause in extraction.clauses
                        if clause.clause_type in data.focus
                    ]
                }
            )

        # Every finding must be grounded in actual evidence.
        grounded, dropped = _ground(
            extraction,
            data.context,
        )

        if dropped:
            logger.warning(
                "Contract agent dropped %d unverified findings",
                dropped,
            )

        return ContractAnalysis(
            **grounded.model_dump(),
            **base,
            dropped_unverified=dropped,
        )

    async def _extract_stage(
        agent,
        stage: str,
        messages,
        schema,
        max_tokens: int,
    ):
        try:
            result = await agent.ask_structured(
                messages,
                schema,
                max_tokens=max_tokens,
            )
            logger.info(
                "Contract extraction stage=%s completed",
                stage,
            )
            return result

        except Exception as exc:
            logger.exception(
                "Contract extraction stage=%s failed: %s",
                stage,
                type(exc).__name__,
            )
            raise