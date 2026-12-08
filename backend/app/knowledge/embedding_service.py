
import logging
from functools import lru_cache

from sentence_transformers import SentenceTransformer

from app.config import get_settings

logger = logging.getLogger(__name__)

# BGE models expect this prefix on search queries.
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


@lru_cache
def _get_model() -> SentenceTransformer:
    """Load and cache the configured sentence-transformer model."""
    name = get_settings().embedding_model
    logger.info("Loading embedding model %s", name)
    return SentenceTransformer(name)


def _validate_vector(
    vector: list[float],
    expected_dimensions: int,
    index: int | None = None,
) -> list[float]:
    """Validate the dimensionality of a single embedding vector."""
    if len(vector) != expected_dimensions:
        location = f" at index {index}" if index is not None else ""
        raise ValueError(
            f"Embedding dimension mismatch{location}: "
            f"expected {expected_dimensions}, got {len(vector)}"
        )

    return vector


def _validate_vectors(
    vectors: list[list[float]],
    expected_dimensions: int,
) -> list[list[float]]:
    """Validate the dimensionality of a batch of embedding vectors."""
    return [
        _validate_vector(vector, expected_dimensions, index)
        for index, vector in enumerate(vectors)
    ]


def embed_documents(texts: list[str]) -> list[list[float]]:
    """Embed chunk texts for storage."""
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


def embed_query(question: str) -> list[float]:
    """Embed one user question for vector search."""
    vector = _get_model().encode(
        QUERY_PREFIX + question,
        normalize_embeddings=True,
        show_progress_bar=False,
    )

    return _validate_vector(
        vector.tolist(),
        get_settings().embedding_dimensions,
    )


def embed_queries(questions: list[str]) -> list[list[float]]:
    """Embed multiple search questions in one model batch.

    Uses the same query prefix, normalization and model as embed_query.
    Returned vectors preserve the input question order.
    """
    if not questions:
        return []

    prefixed_questions = [
        QUERY_PREFIX + question for question in questions
    ]

    settings = get_settings()

    vectors = _get_model().encode(
        prefixed_questions,
        batch_size=settings.embedding_batch_size,
        normalize_embeddings=True,
        show_progress_bar=False,
    )

    return _validate_vectors(
        vectors.tolist(),
        settings.embedding_dimensions,
    )
