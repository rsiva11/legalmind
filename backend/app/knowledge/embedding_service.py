
"""Embedding generation and bounded static-query caching."""

import logging

from functools import lru_cache
from threading import Lock

from sentence_transformers import SentenceTransformer

from app.config import get_settings


logger = logging.getLogger(__name__)

QUERY_PREFIX = (
    "Represent this sentence for searching "
    "relevant passages: "
)

_STATIC_CACHE_SIZE = 16
_static_cache_lock = Lock()


@lru_cache
def _get_model() -> SentenceTransformer:
    """Load the configured embedding model."""

    name = get_settings().embedding_model

    logger.info(
        "Loading embedding model %s",
        name,
    )

    return SentenceTransformer(name)


def _validate_vector(
    vector: list[float],
    expected_dimensions: int,
    index: int | None = None,
) -> list[float]:

    if len(vector) != expected_dimensions:
        location = (
            f" at index {index}"
            if index is not None
            else ""
        )

        raise ValueError(
            f"Embedding dimension mismatch{location}: "
            f"expected {expected_dimensions}, "
            f"got {len(vector)}"
        )

    return vector


def _validate_vectors(
    vectors: list[list[float]],
    expected_dimensions: int,
) -> list[list[float]]:

    return [
        _validate_vector(
            vector,
            expected_dimensions,
            index,
        )
        for index, vector in enumerate(vectors)
    ]


def embed_documents(
    texts: list[str],
) -> list[list[float]]:
    """Embed document chunks without caching their contents."""

    if not texts:
        return []

    settings = get_settings()

    vectors = _get_model().encode(
        texts,
        batch_size=settings.embedding_batch_size,
        normalize_embeddings=True,
        show_progress_bar=False,
    )

    return _validate_vectors(
        vectors.tolist(),
        settings.embedding_dimensions,
    )


def embed_query(
    question: str,
) -> list[float]:
    """Embed a private user query without caching it."""

    settings = get_settings()

    vector = _get_model().encode(
        QUERY_PREFIX + question,
        normalize_embeddings=True,
        show_progress_bar=False,
    )

    return _validate_vector(
        vector.tolist(),
        settings.embedding_dimensions,
    )


def embed_queries(
    questions: list[str],
) -> list[list[float]]:
    """Embed multiple queries in a single model operation."""

    if not questions:
        return []

    settings = get_settings()

    prefixed_questions = [
        QUERY_PREFIX + question
        for question in questions
    ]

    vectors = _get_model().encode(
        prefixed_questions,
        batch_size=settings.embedding_batch_size,
        normalize_embeddings=True,
        show_progress_bar=False,
    )

    resolved = _validate_vectors(
        vectors.tolist(),
        settings.embedding_dimensions,
    )

    if len(resolved) != len(questions):
        raise RuntimeError(
            "Embedding batch size mismatch"
        )

    return resolved


@lru_cache(maxsize=_STATIC_CACHE_SIZE)
def _cached_static_embeddings(
    questions: tuple[str, ...],
    model_name: str,
    dimensions: int,
    batch_size: int,
) -> tuple[tuple[float, ...], ...]:
    """Cache immutable vectors for predefined application queries.

    Model configuration forms part of the cache identity.
    """

    vectors = embed_queries(
        list(questions)
    )

    _validate_vectors(
        vectors,
        dimensions,
    )

    logger.info(
        "Static retrieval embeddings generated: "
        "model=%s queries=%d dimensions=%d",
        model_name,
        len(questions),
        dimensions,
    )

    return tuple(
        tuple(vector)
        for vector in vectors
    )


def embed_static_queries(
    questions: list[str],
) -> list[list[float]]:
    """Reuse embeddings for non-sensitive application queries.

    Callers must supply predefined application-controlled
    queries only. Never pass private user questions or
    uploaded document content to this function.
    """

    if not questions:
        return []

    settings = get_settings()

    # Prevent simultaneous cold-cache requests from
    # computing the same embeddings multiple times.
    with _static_cache_lock:
        vectors = _cached_static_embeddings(
            tuple(questions),
            settings.embedding_model,
            settings.embedding_dimensions,
            settings.embedding_batch_size,
        )

    # Return independent lists so callers cannot
    # mutate the cached vectors.
    return [
        list(vector)
        for vector in vectors
    ]


def clear_static_embedding_cache() -> None:
    """Invalidate static query embeddings when required."""

    with _static_cache_lock:
        _cached_static_embeddings.cache_clear()
