"""Non-destructive vector index provisioning and readiness verification."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging

from pymongo.errors import CollectionInvalid, OperationFailure, PyMongoError
from pymongo.operations import SearchIndexModel

logger = logging.getLogger(__name__)


class SearchIndexError(RuntimeError):
    """Safe operator-facing index initialization error."""


@dataclass(frozen=True)
class SearchIndexSpec:
    collection: str
    name: str
    dimensions: int
    filters: tuple[str, ...]

    @property
    def definition(self) -> dict:
        return {"fields": [
            {"type": "vector", "path": "embedding",
             "numDimensions": self.dimensions, "similarity": "cosine"},
            *({"type": "filter", "path": path} for path in self.filters),
        ]}


def document_index_spec(settings) -> SearchIndexSpec:
    return SearchIndexSpec(settings.chunks_collection, settings.vector_index_name,
                           settings.embedding_dimensions,
                           ("document_id", "metadata.clause_types"))


def knowledge_index_spec(settings) -> SearchIndexSpec:
    return SearchIndexSpec(settings.knowledge_collection, settings.knowledge_vector_index_name,
                           settings.embedding_dimensions, ("source_id", "jurisdiction"))


def validate_definition(index: dict, spec: SearchIndexSpec) -> None:
    """Verify required fields without requiring a rebuild for extra filters."""
    definition = index.get("latestDefinition")
    fields = definition.get("fields") if isinstance(definition, dict) else None
    if index.get("type") != "vectorSearch" or not isinstance(fields, list):
        raise SearchIndexError(f"Incompatible vector index {spec.name}; operator review required")
    vectors = [field for field in fields if isinstance(field, dict)
               and field.get("type") == "vector" and field.get("path") == "embedding"]
    filters = {field.get("path") for field in fields if isinstance(field, dict)
               and field.get("type") == "filter" and isinstance(field.get("path"), str)}
    if (len(vectors) != 1 or vectors[0].get("numDimensions") != spec.dimensions
            or vectors[0].get("similarity") != "cosine"
            or not set(spec.filters).issubset(filters)):
        raise SearchIndexError(f"Incompatible vector index {spec.name}; operator review required")


def is_ready(index: dict, spec: SearchIndexSpec) -> bool:
    validate_definition(index, spec)
    if index.get("status") in {"FAILED", "DELETING", "STALE"}:
        raise SearchIndexError(f"Vector index {spec.name} has an unhealthy status; operator review required")
    return index.get("status") == "READY" and index.get("queryable") is True


async def find_index(collection, name: str) -> dict | None:
    cursor = await collection.list_search_indexes(name=name)
    try:
        async for index in cursor:
            if index.get("name") == name:
                return index
        return None
    finally:
        await cursor.close()


async def ensure_search_index(db, spec: SearchIndexSpec, *, timeout_seconds: float,
                              check_only: bool = False) -> None:
    """Create only missing indexes; never drop or update existing indexes."""
    if spec.dimensions <= 0:
        raise SearchIndexError("Embedding dimensions must be positive")
    try:
        async with asyncio.timeout(timeout_seconds):
            if spec.collection not in await db.list_collection_names():
                if check_only:
                    raise SearchIndexError(f"Missing vector collection {spec.collection}")
                try:
                    await db.create_collection(spec.collection)
                except CollectionInvalid:
                    # A concurrent creator may already have created it.
                    pass
                except OperationFailure as exc:
                    if exc.code != 48:  # NamespaceExists
                        raise
            collection = db[spec.collection]
            existing = await find_index(collection, spec.name)
            if existing is None:
                if check_only:
                    raise SearchIndexError(f"Missing vector index {spec.name}")
                try:
                    await collection.create_search_index(SearchIndexModel(
                        name=spec.name, type="vectorSearch", definition=spec.definition,
                    ))
                except OperationFailure:
                    # Accept a competing creation only if the index now exists.
                    if await find_index(collection, spec.name) is None:
                        raise
                logger.info("Vector index requested: %s", spec.name)
            while True:
                if existing is not None and is_ready(existing, spec):
                    logger.info("Vector index ready: %s", spec.name)
                    return
                if check_only:
                    raise SearchIndexError(f"Vector index {spec.name} is not ready")
                await asyncio.sleep(2)
                existing = await find_index(collection, spec.name)
    except TimeoutError:
        raise SearchIndexError(f"Timed out waiting for vector index {spec.name}") from None
    except PyMongoError as exc:
        logger.error("Vector index operation failed: %s", type(exc).__name__)
        raise SearchIndexError(
            f"Vector index {spec.name} unavailable; verify vector-search support and permissions"
        ) from None
