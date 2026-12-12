
"""Batched document-scoped retrieval with evidence guardrails."""

from __future__ import annotations

import logging
import time

from fastapi.concurrency import run_in_threadpool

from app.config import get_settings
from app.guardrails.retrieval_guardrail import (
    filter_retrieved,
)
from app.knowledge import vector_store
from app.knowledge.embedding_service import (
    embed_query,
    embed_queries,
    embed_static_queries,
)
from app.schemas.document import (
    RetrievalResult,
    RetrievedChunk,
)


logger = logging.getLogger(__name__)


def _elapsed_ms(started: float) -> int:

    return max(
        0,
        int(
            (time.perf_counter() - started)
            * 1000
        ),
    )


def _resolve_top_k(
    top_k: int | None,
    default_top_k: int,
) -> int:

    k = (
        default_top_k
        if top_k is None
        else top_k
    )

    if (
        isinstance(k, bool)
        or not isinstance(k, int)
        or k <= 0
    ):

        raise ValueError(
            "top_k must be a positive integer"
        )

    return k


def _validate_question(
    question: str,
) -> None:

    if (
        not isinstance(question, str)
        or not question.strip()
    ):

        raise ValueError(
            "Retrieval question must be non-empty"
        )


def _build_result(
    *,
    question: str,
    document_id: str,
    hits: list[dict],
    top_k: int,
    minimum_score: float,
) -> RetrievalResult:
    """Convert database hits into guarded evidence."""

    candidates: list[RetrievedChunk] = []

    for hit in hits:

        if hit["document_id"] != document_id:

            raise RuntimeError(
                "Retrieved evidence document mismatch"
            )

        if hit["score"] < minimum_score:
            continue

        metadata = (
            hit.get("metadata")
            or {}
        )

        candidates.append(
            RetrievedChunk(
                document_id=hit["document_id"],
                chunk_index=hit["chunk_index"],
                page_number=hit["page_number"],
                text=hit["text"],
                score=hit["score"],
                clause_types=metadata.get(
                    "clause_types",
                    [],
                ),
            )
        )

    # Evidence guardrails remain mandatory for
    # every query, including identical-vector queries.
    chunks, findings = filter_retrieved(
        candidates,
        document_id,
    )

    withheld = sum(
        finding.action == "block"
        for finding in findings
    )

    logger.debug(
        "Retrieval guardrails completed: "
        "hits=%d retained=%d withheld=%d top_k=%d",
        len(hits),
        len(chunks),
        withheld,
        top_k,
    )

    return RetrievalResult(
        question=question,
        found=bool(chunks),
        chunks=chunks,
        guardrail_findings=findings,
    )


async def retrieve(
    question: str,
    document_id: str,
    top_k: int | None = None,
) -> RetrievalResult:
    """Execute document-scoped retrieval for one question.

    Private user questions are never persisted
    in the static embedding cache.
    """

    _validate_question(
        question
    )

    settings = get_settings()

    k = _resolve_top_k(
        top_k,
        settings.retrieval_top_k,
    )

    started = time.perf_counter()

    embedding_started = time.perf_counter()

    vector = await run_in_threadpool(
        embed_query,
        question,
    )

    embedding_ms = _elapsed_ms(
        embedding_started
    )

    search_started = time.perf_counter()

    hits = await vector_store.search(
        vector,
        document_id,
        k,
    )

    search_ms = _elapsed_ms(
        search_started
    )

    filtering_started = time.perf_counter()

    result = _build_result(
        question=question,
        document_id=document_id,
        hits=hits,
        top_k=k,
        minimum_score=settings.retrieval_min_score,
    )

    filtering_ms = _elapsed_ms(
        filtering_started
    )

    logger.info(
        "Document retrieval completed: "
        "embedding_ms=%d search_ms=%d "
        "filtering_ms=%d total_ms=%d "
        "retained_chunks=%d",
        embedding_ms,
        search_ms,
        filtering_ms,
        _elapsed_ms(started),
        len(result.chunks),
    )

    return result


async def retrieve_many(
    questions: list[str],
    document_id: str,
    top_k: int | None = None,
    concurrency: int = 4,
    *,
    cache_static_queries: bool = False,
) -> list[RetrievalResult]:
    """Execute coverage-preserving multi-query retrieval.

    Query embeddings are generated in a single batch.
    Identical vectors are searched once within that batch.
    Database search concurrency remains bounded.

    Static embedding caching must only be enabled by
    trusted callers supplying application-defined queries.
    """

    if not questions:
        return []

    if len(questions) > vector_store.MAX_BATCH_QUERIES:

        raise ValueError(
            "Retrieval batch exceeds maximum query count"
        )

    if (
        isinstance(concurrency, bool)
        or not isinstance(concurrency, int)
        or not 1 <= concurrency <= (
            vector_store.MAX_SEARCH_CONCURRENCY
        )
    ):

        raise ValueError(
            "Invalid retrieval concurrency"
        )

    for question in questions:

        _validate_question(
            question
        )

    settings = get_settings()

    k = _resolve_top_k(
        top_k,
        settings.retrieval_top_k,
    )

    started = time.perf_counter()

    embedding_fn = (
        embed_static_queries
        if cache_static_queries
        else embed_queries
    )

    # Preserve original query order while avoiding
    # unnecessary duplicate embedding calculations.
    unique_questions = list(
        dict.fromkeys(questions)
    )

    embedding_started = time.perf_counter()

    unique_vectors = await run_in_threadpool(
        embedding_fn,
        unique_questions,
    )

    embedding_ms = _elapsed_ms(
        embedding_started
    )

    if len(unique_vectors) != len(unique_questions):

        raise RuntimeError(
            "Embedding batch returned an "
            "unexpected number of vectors"
        )

    vectors_by_question = dict(
        zip(
            unique_questions,
            unique_vectors,
        )
    )

    ordered_vectors = [
        vectors_by_question[question]
        for question in questions
    ]

    search_started = time.perf_counter()

    hit_batches = await vector_store.search_many(
        ordered_vectors,
        document_id,
        k,
        concurrency=concurrency,
    )

    search_ms = _elapsed_ms(
        search_started
    )

    if len(hit_batches) != len(questions):

        raise RuntimeError(
            "Vector search batch returned an "
            "unexpected number of results"
        )

    filtering_started = time.perf_counter()

    results = [
        _build_result(
            question=question,
            document_id=document_id,
            hits=hits,
            top_k=k,
            minimum_score=(
                settings.retrieval_min_score
            ),
        )
        for question, hits in zip(
            questions,
            hit_batches,
        )
    ]

    filtering_ms = _elapsed_ms(
        filtering_started
    )

    retained_chunks = sum(
        len(result.chunks)
        for result in results
    )

    withheld_findings = sum(
        finding.action == "block"
        for result in results
        for finding in result.guardrail_findings
    )

    logger.info(
        "Multi-query retrieval completed: "
        "queries=%d unique_questions=%d "
        "concurrency=%d static_cache_enabled=%s "
        "embedding_ms=%d search_ms=%d "
        "filtering_ms=%d total_ms=%d "
        "retained_chunks=%d withheld_findings=%d",
        len(questions),
        len(unique_questions),
        concurrency,
        cache_static_queries,
        embedding_ms,
        search_ms,
        filtering_ms,
        _elapsed_ms(started),
        retained_chunks,
        withheld_findings,
    )

    return results
