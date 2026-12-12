
"""Document-scoped MongoDB vector storage and retrieval."""

from __future__ import annotations

import asyncio
import logging
import math
import time

from collections.abc import Sequence
from copy import deepcopy

from pymongo.operations import SearchIndexModel

from app.config import get_settings
from app.database.mongodb import get_database
from app.schemas.document import Chunk


logger = logging.getLogger(__name__)


DEFAULT_SEARCH_CONCURRENCY = 4

MAX_SEARCH_CONCURRENCY = 8

MAX_BATCH_QUERIES = 64


def _collection():
    """Return the configured document chunk collection."""

    return get_database()[
        get_settings().chunks_collection
    ]


def _elapsed_ms(started: float) -> int:

    return max(
        0,
        int(
            (time.perf_counter() - started)
            * 1000
        ),
    )


def _validate_document_id(
    document_id: str,
) -> None:

    if (
        not isinstance(document_id, str)
        or not document_id.strip()
    ):
        raise ValueError(
            "Document ID must be a non-empty string"
        )


def _validate_limit(
    limit: int,
) -> None:

    if (
        isinstance(limit, bool)
        or not isinstance(limit, int)
        or limit <= 0
    ):
        raise ValueError(
            "Search limit must be a positive integer"
        )


def _validate_vector(
    vector: Sequence[float],
) -> tuple[float, ...]:
    """Validate embedding dimensions and numeric values."""

    expected_dimensions = (
        get_settings().embedding_dimensions
    )

    if len(vector) != expected_dimensions:

        raise ValueError(
            "Embedding dimension mismatch: "
            f"expected {expected_dimensions}, "
            f"got {len(vector)}"
        )

    normalized: list[float] = []

    for value in vector:

        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
        ):
            raise ValueError(
                "Embedding contains a non-numeric value"
            )

        numeric = float(value)

        if not math.isfinite(numeric):

            raise ValueError(
                "Embedding contains a non-finite value"
            )

        normalized.append(numeric)

    if not any(normalized):

        raise ValueError(
            "Embedding cannot be a zero vector"
        )

    return tuple(normalized)


async def ensure_vector_index() -> None:
    """Create the configured MongoDB vector index if missing."""

    settings = get_settings()

    db = get_database()

    if (
        settings.chunks_collection
        not in await db.list_collection_names()
    ):

        await db.create_collection(
            settings.chunks_collection
        )

        logger.info(
            "Created vector collection: %s",
            settings.chunks_collection,
        )

    collection = _collection()

    cursor = await collection.list_search_indexes()

    try:

        existing = {
            index["name"]
            async for index in cursor
        }

    finally:

        await cursor.close()

    if settings.vector_index_name in existing:
        return

    model = SearchIndexModel(
        name=settings.vector_index_name,
        type="vectorSearch",
        definition={
            "fields": [
                {
                    "type": "vector",
                    "path": "embedding",
                    "numDimensions": (
                        settings.embedding_dimensions
                    ),
                    "similarity": "cosine",
                },
                {
                    "type": "filter",
                    "path": "document_id",
                },
                {
                    "type": "filter",
                    "path": "metadata.clause_types",
                },
            ]
        },
    )

    await collection.create_search_index(
        model
    )

    logger.info(
        "Vector index creation requested: %s",
        settings.vector_index_name,
    )


async def add_chunks(
    document_id: str,
    chunks: list[Chunk],
    vectors: list[list[float]],
) -> int:
    """Persist document chunks and validated embeddings."""

    _validate_document_id(
        document_id
    )

    if len(chunks) != len(vectors):

        raise ValueError(
            "Chunks and vectors must have equal lengths"
        )

    if not chunks:
        return 0

    chunk_indices = [
        chunk.chunk_index
        for chunk in chunks
    ]

    if len(chunk_indices) != len(set(chunk_indices)):

        raise ValueError(
            "Duplicate document chunk indices"
        )

    validated_vectors = [
        _validate_vector(vector)
        for vector in vectors
    ]

    documents = [
        {
            "document_id": document_id,
            "chunk_index": chunk.chunk_index,
            "page_number": chunk.page_number,
            "text": chunk.text,
            "metadata": chunk.metadata.model_dump(),
            "embedding": list(vector),
        }
        for chunk, vector in zip(
            chunks,
            validated_vectors,
        )
    ]

    started = time.perf_counter()

    result = await _collection().insert_many(
        documents
    )

    inserted = len(
        result.inserted_ids
    )

    logger.info(
        "Document vectors inserted: "
        "chunks=%d duration_ms=%d",
        inserted,
        _elapsed_ms(started),
    )

    return inserted


def _build_search_pipeline(
    *,
    query_vector: Sequence[float],
    document_id: str,
    limit: int,
) -> list[dict]:
    """Build a document-isolated vector-search pipeline."""

    settings = get_settings()

    return [
        {
            "$vectorSearch": {
                "index": settings.vector_index_name,
                "path": "embedding",
                "queryVector": list(query_vector),
                "numCandidates": max(
                    limit * 20,
                    100,
                ),
                "limit": limit,
                "filter": {
                    "document_id": document_id,
                },
            }
        },
        {
            "$project": {
                "_id": 0,
                "document_id": 1,
                "chunk_index": 1,
                "page_number": 1,
                "text": 1,
                "metadata": 1,
                "score": {
                    "$meta": "vectorSearchScore",
                },
            }
        },
    ]


def _validate_hit(
    hit: dict,
    document_id: str,
) -> None:
    """Reject malformed or cross-document search results."""

    if hit.get("document_id") != document_id:

        raise RuntimeError(
            "Vector search returned evidence "
            "belonging to another document"
        )

    index = hit.get("chunk_index")

    if (
        isinstance(index, bool)
        or not isinstance(index, int)
        or index < 0
    ):

        raise RuntimeError(
            "Vector search returned an invalid chunk index"
        )

    score = hit.get("score")

    if (
        isinstance(score, bool)
        or not isinstance(score, (int, float))
        or not math.isfinite(score)
        or not 0 <= score <= 1
    ):

        raise RuntimeError(
            "Vector search returned an invalid score"
        )

    if not isinstance(
        hit.get("text"),
        str,
    ):

        raise RuntimeError(
            "Vector search returned invalid evidence text"
        )


async def _execute_search(
    *,
    collection,
    query_vector: Sequence[float],
    document_id: str,
    limit: int,
) -> list[dict]:
    """Execute one validated database vector search."""

    pipeline = _build_search_pipeline(
        query_vector=query_vector,
        document_id=document_id,
        limit=limit,
    )

    cursor = await collection.aggregate(
        pipeline,
        batchSize=limit,
    )

    results: list[dict] = []

    seen_indices: set[int] = set()

    try:

        async for hit in cursor:

            _validate_hit(
                hit,
                document_id,
            )

            index = hit["chunk_index"]

            if index in seen_indices:

                raise RuntimeError(
                    "Vector search returned "
                    "duplicate chunk identities"
                )

            seen_indices.add(index)

            results.append(hit)

            if len(results) > limit:

                raise RuntimeError(
                    "Vector search exceeded requested limit"
                )

    finally:

        await cursor.close()

    return results


async def search(
    query_vector: list[float],
    document_id: str,
    limit: int = 5,
) -> list[dict]:
    """Execute a single document-scoped vector search."""

    _validate_document_id(
        document_id
    )

    _validate_limit(limit)

    vector = _validate_vector(
        query_vector
    )

    started = time.perf_counter()

    results = await _execute_search(
        collection=_collection(),
        query_vector=vector,
        document_id=document_id,
        limit=limit,
    )

    logger.info(
        "Vector search completed: "
        "limit=%d results=%d duration_ms=%d",
        limit,
        len(results),
        _elapsed_ms(started),
    )

    return results


async def search_many(
    query_vectors: Sequence[Sequence[float]],
    document_id: str,
    limit: int = 5,
    *,
    concurrency: int = DEFAULT_SEARCH_CONCURRENCY,
) -> list[list[dict]]:
    """Execute multiple independent vector searches.

    Guarantees:
    - Input and output ordering are preserved.
    - Identical vectors are searched only once per batch.
    - Every search remains restricted to one document.
    - Original MongoDB ranking and scoring are retained.
    - Concurrency is bounded.
    - Partial failures propagate to the caller.
    - Results are not cached across separate requests.
    """

    _validate_document_id(
        document_id
    )

    _validate_limit(limit)

    if (
        isinstance(concurrency, bool)
        or not isinstance(concurrency, int)
        or not 1 <= concurrency <= MAX_SEARCH_CONCURRENCY
    ):

        raise ValueError(
            "Search concurrency must be between "
            f"1 and {MAX_SEARCH_CONCURRENCY}"
        )

    if not query_vectors:
        return []

    if len(query_vectors) > MAX_BATCH_QUERIES:

        raise ValueError(
            f"Search batch exceeds {MAX_BATCH_QUERIES} queries"
        )

    started = time.perf_counter()

    vectors = [
        _validate_vector(vector)
        for vector in query_vectors
    ]

    # Deduplicate only identical numeric vectors.
    # Similar but distinct vectors are not merged.
    unique_vectors = list(
        dict.fromkeys(vectors)
    )

    collection = _collection()

    semaphore = asyncio.Semaphore(
        concurrency
    )

    queue_waits: list[int] = []

    search_durations: list[int] = []

    async def execute(
        vector: tuple[float, ...],
    ) -> list[dict]:

        queued_at = time.perf_counter()

        async with semaphore:

            queue_waits.append(
                _elapsed_ms(queued_at)
            )

            search_started = time.perf_counter()

            results = await _execute_search(
                collection=collection,
                query_vector=vector,
                document_id=document_id,
                limit=limit,
            )

            search_durations.append(
                _elapsed_ms(search_started)
            )

            return results

    # TaskGroup prevents unfinished sibling searches
    # from continuing after a failed retrieval batch.
    async with asyncio.TaskGroup() as group:

        tasks = {
            vector: group.create_task(
                execute(vector),
                name=f"vector-search:{index}",
            )
            for index, vector in enumerate(
                unique_vectors
            )
        }

    unique_results = {
        vector: task.result()
        for vector, task in tasks.items()
    }

    # Independent copies protect query-level consumers
    # from accidentally modifying shared results.
    ordered_results = [
        deepcopy(
            unique_results[vector]
        )
        for vector in vectors
    ]

    logger.info(
        "Vector search batch completed: "
        "requested_queries=%d unique_queries=%d "
        "duplicate_queries=%d concurrency=%d "
        "total_hits=%d max_queue_wait_ms=%d "
        "max_search_ms=%d total_duration_ms=%d",
        len(vectors),
        len(unique_vectors),
        len(vectors) - len(unique_vectors),
        concurrency,
        sum(
            len(results)
            for results in ordered_results
        ),
        max(queue_waits, default=0),
        max(search_durations, default=0),
        _elapsed_ms(started),
    )

    return ordered_results


async def delete_document(
    document_id: str,
) -> int:
    """Delete only vectors belonging to the target document."""

    _validate_document_id(
        document_id
    )

    result = await _collection().delete_many(
        {
            "document_id": document_id,
        }
    )

    return result.deleted_count
