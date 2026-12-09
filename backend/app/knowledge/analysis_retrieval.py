
"""Multi-query retrieval and coverage-aware contract context selection."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from app.config import get_settings
from app.knowledge.context_builder import build_context
from app.knowledge.retriever import retrieve_many
from app.schemas.document import (
    BuiltContext,
    RetrievalResult,
    RetrievedChunk,
)

logger = logging.getLogger(__name__)


FACT_QUERIES = {
    "parties": (
        "Who are the parties to this agreement "
        "and what are their roles?"
    ),
    "effective_date": (
        "What is the effective date of the agreement?"
    ),
    "term_or_expiry": (
        "What is the term or expiry date of the agreement?"
    ),
    "termination_notice": (
        "What notice period allows a party to terminate "
        "the agreement, excluding breach cure and non-renewal?"
    ),
    "breach_cure_period": (
        "After notice of a material breach, how long does "
        "the breaching party have to cure or remedy it?"
    ),
    "non_renewal_notice": (
        "How many days of advance written notice are required "
        "to prevent automatic renewal or extension?"
    ),
    "payment_terms": (
        "What are the payment terms and when are invoices due?"
    ),
    "governing_law": (
        "Which law governs the agreement and which courts "
        "have jurisdiction?"
    ),
}

CLAUSE_QUERIES = {
    "termination": (
        "termination of the agreement, grounds and consequences"
    ),
    "confidentiality": (
        "confidentiality and non-disclosure obligations"
    ),
    "payment": (
        "fees, invoices, payment and late payment interest"
    ),
    "liability": (
        "limitation of liability and damages cap"
    ),
    "indemnity": (
        "indemnification and hold harmless obligations"
    ),
    "renewal": (
        "automatic renewal and extension of the term"
    ),
    "governing_law": (
        "governing law and jurisdiction"
    ),
    "dispute_resolution": (
        "dispute resolution, arbitration or mediation"
    ),
    "intellectual_property": (
        "intellectual property ownership and licence"
    ),
    "force_majeure": "force majeure events",
    "data_protection": (
        "personal data protection and data processing"
    ),
    "warranties": (
        "warranties, representations and disclaimers"
    ),
    "notices": (
        "notices, delivery methods and notice addresses"
    ),
}

RetrieveFn = Callable[..., Awaitable[RetrievalResult]]

CRITICAL_FACTS = (
    "parties",
    "effective_date",
    "term_or_expiry",
    "governing_law",
)


@dataclass
class ChunkMatch:
    """One unique chunk and its query-specific retrieval scores."""

    chunk: RetrievedChunk

    query_scores: dict[str, float] = field(
        default_factory=dict
    )

    @property
    def best_score(self) -> float:
        return max(self.query_scores.values())

    @property
    def hits(self) -> int:
        return len(self.query_scores)

    def add(
        self,
        query: str,
        chunk: RetrievedChunk,
    ) -> None:
        previous = self.query_scores.get(
            query,
            float("-inf"),
        )

        self.query_scores[query] = max(
            previous,
            chunk.score,
        )

        if chunk.score > self.chunk.score:
            self.chunk = chunk


@dataclass
class AnalysisRetrieval:
    """Internal retrieval results with query provenance."""

    result: RetrievalResult
    matches: dict[int, ChunkMatch]
    queries: tuple[str, ...]


def _rank_key(match: ChunkMatch):
    """Preserve deterministic similarity-first ranking."""

    return (
        -match.best_score,
        -match.hits,
        match.chunk.chunk_index,
    )


async def _collect(
    document_id: str,
    *,
    retrieve_fn: RetrieveFn | None = None,
    top_k: int | None = None,
    concurrency: int = 4,
) -> AnalysisRetrieval:

    settings = get_settings()

    k = (
        settings.analysis_top_k_per_query
        if top_k is None
        else top_k
    )

    if k <= 0:
        raise ValueError(
            "top_k must be a positive integer"
        )

    queries = tuple(
        dict.fromkeys([
            *FACT_QUERIES.values(),
            *CLAUSE_QUERIES.values(),
        ])
    )

    concurrency = max(1, concurrency)

    if retrieve_fn is None:
        results = await retrieve_many(
            list(queries),
            document_id,
            k,
            concurrency=concurrency,
        )

    else:
        semaphore = asyncio.Semaphore(concurrency)

        async def one(query: str) -> RetrievalResult:
            async with semaphore:
                return await retrieve_fn(
                    query,
                    document_id,
                    k,
                )

        results = await asyncio.gather(
            *(one(query) for query in queries)
        )

    if len(results) != len(queries):
        raise RuntimeError(
            "Unexpected number of retrieval results"
        )

    matches: dict[int, ChunkMatch] = {}

    for query, result in zip(queries, results):
        for chunk in result.chunks:

            # Defence in depth: never accept evidence
            # belonging to another document.
            if chunk.document_id != document_id:
                raise RuntimeError(
                    "Retrieved evidence document mismatch"
                )

            match = matches.setdefault(
                chunk.chunk_index,
                ChunkMatch(chunk=chunk),
            )

            # The same document/chunk identity must
            # always refer to the same source content.
            if (
                match.chunk.text != chunk.text
                or match.chunk.page_number
                != chunk.page_number
            ):
                raise RuntimeError(
                    "Conflicting retrieved chunk identity"
                )

            match.add(query, chunk)

    findings = list({
        (
            finding.code,
            finding.field,
            finding.action,
        ): finding
        for result in results
        for finding in result.guardrail_findings
    }.values())

    ranked = sorted(
        matches.values(),
        key=_rank_key,
    )

    chunks = [
        match.chunk
        for match in ranked
    ]

    logger.info(
        "Analysis retrieval: queries=%d unique_chunks=%d",
        len(queries),
        len(chunks),
    )

    return AnalysisRetrieval(
        result=RetrievalResult(
            question="full analysis",
            found=bool(chunks),
            chunks=chunks,
            guardrail_findings=findings,
        ),
        matches=matches,
        queries=queries,
    )


async def retrieve_for_analysis(
    document_id: str,
    *,
    retrieve_fn: RetrieveFn | None = None,
    top_k: int | None = None,
    concurrency: int = 4,
) -> RetrievalResult:
    """Return deduplicated, similarity-ranked evidence.

    The existing public ranking contract is preserved.
    Coverage-aware ordering is applied during full
    analysis context construction.
    """

    collected = await _collect(
        document_id,
        retrieve_fn=retrieve_fn,
        top_k=top_k,
        concurrency=concurrency,
    )

    return collected.result


def _coverage_order(
    collected: AnalysisRetrieval,
) -> list[RetrievedChunk]:
    """Prioritize query coverage before redundant evidence.

    Query matches indicate retrieval coverage, not
    confirmation that a contractual fact exists.
    """

    ranked = sorted(
        collected.matches.values(),
        key=_rank_key,
    )

    selected: list[RetrievedChunk] = []
    selected_ids: set[int] = set()

    def add(match: ChunkMatch) -> None:
        index = match.chunk.chunk_index

        if index not in selected_ids:
            selected_ids.add(index)
            selected.append(match.chunk)

    def best_for(query: str) -> ChunkMatch | None:
        candidates = [
            match
            for match in ranked
            if query in match.query_scores
        ]

        if not candidates:
            return None

        return min(
            candidates,
            key=lambda match: (
                -match.query_scores[query],
                *_rank_key(match),
            ),
        )

    # Phase 1: protect essential contractual facts.
    for fact in CRITICAL_FACTS:
        match = best_for(FACT_QUERIES[fact])

        if match is not None:
            add(match)

    # Phase 2: prioritize one representative passage
    # for every remaining fact and clause query.
    remaining_queries = [
        query
        for key, query in FACT_QUERIES.items()
        if key not in CRITICAL_FACTS
    ]

    remaining_queries.extend(
        CLAUSE_QUERIES.values()
    )

    representatives: dict[int, ChunkMatch] = {}

    for query in remaining_queries:
        match = best_for(query)

        if match is not None:
            representatives[
                match.chunk.chunk_index
            ] = match

    for match in sorted(
        representatives.values(),
        key=_rank_key,
    ):
        add(match)

    # Phase 3: fill remaining capacity with other
    # relevant evidence in existing ranking order.
    for match in ranked:
        add(match)

    return selected


def _log_coverage(
    collected: AnalysisRetrieval,
    context: BuiltContext,
) -> None:
    """Log retrieval coverage without logging contract text."""

    included = {
        evidence.chunk_index
        for evidence in context.evidence
    }

    available_queries = {
        query
        for match in collected.matches.values()
        for query in match.query_scores
    }

    included_queries = {
        query
        for index, match in collected.matches.items()
        if index in included
        for query in match.query_scores
    }

    critical_top_hits = {}

    for key in CRITICAL_FACTS:
        query = FACT_QUERIES[key]

        candidates = [
            match
            for match in collected.matches.values()
            if query in match.query_scores
        ]

        if not candidates:
            critical_top_hits[key] = "no_match"
            continue

        best = min(
            candidates,
            key=lambda match: (
                -match.query_scores[query],
                *_rank_key(match),
            ),
        )

        critical_top_hits[key] = (
            "included"
            if best.chunk.chunk_index in included
            else "excluded"
        )

    logger.info(
        "Analysis context coverage: "
        "queries=%d matched_queries=%d "
        "represented_queries=%d "
        "retrieved_chunks=%d included_chunks=%d "
        "context_chars=%d truncated=%s "
        "critical_top_hits=%s",
        len(collected.queries),
        len(available_queries),
        len(included_queries),
        len(collected.matches),
        len(context.evidence),
        len(context.text),
        context.truncated,
        critical_top_hits,
    )


async def build_analysis_context(
    document_id: str,
    **kwargs,
) -> BuiltContext:
    """Build a bounded, coverage-prioritized evidence context."""

    collected = await _collect(
        document_id,
        **kwargs,
    )

    ordered = _coverage_order(collected)

    prioritized = collected.result.model_copy(
        update={"chunks": ordered}
    )

    context = build_context(
        prioritized,
        max_chars=get_settings().analysis_context_max_chars,
    )

    _log_coverage(
        collected,
        context,
    )

    return context
