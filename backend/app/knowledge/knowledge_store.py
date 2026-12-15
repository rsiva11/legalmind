import logging
from typing import Protocol

from app.database.search_indexes import ensure_search_index, knowledge_index_spec

from app.config import get_settings
from app.database.mongodb import get_database

logger = logging.getLogger(__name__)


class KnowledgeBackend(Protocol):
    async def replace_source(self, source_id: str, docs: list[dict]) -> int: ...
    async def search(self, vector: list[float], limit: int, source_ids: list[str]) -> list[dict]: ...


class MongoKnowledgeBackend:
    """Legal knowledge lives in its own collection and index, never beside contract chunks."""

    def _col(self):
        return get_database()[get_settings().knowledge_collection]

    async def ensure_index(self) -> None:
        settings = get_settings()
        await ensure_search_index(get_database(), knowledge_index_spec(settings),
                                  timeout_seconds=settings.database_init_timeout_seconds)

    async def replace_source(self, source_id: str, docs: list[dict]) -> int:
        """Atomically replace one source while preserving its old version on failure."""
        col = self._col()

        if any(doc.get("source_id") != source_id for doc in docs):
            raise ValueError(
                "All documents must belong to the source being replaced"
            )

        async with col.database.client.start_session() as session:
            async with await session.start_transaction():
                await col.delete_many(
                    {"source_id": source_id},
                    session=session,
                )

                if not docs:
                    return 0

                result = await col.insert_many(
                    docs,
                    session=session,
                )

                return len(result.inserted_ids)


    
    async def search(self, vector: list[float], limit: int, source_ids: list[str]) -> list[dict]:
        s = get_settings()
        pipeline = [
            {
                "$vectorSearch": {
                    "index": s.knowledge_vector_index_name,
                    "path": "embedding",
                    "queryVector": vector,
                    "numCandidates": max(limit * 20, 100),
                    "limit": limit,
                    "filter": {"source_id": {"$in": source_ids}},
                }
            },
            {
                "$project": {
                    "_id": 0, "source_id": 1, "source_sha256": 1, "chunk_index": 1,
                    "page_number": 1, "text": 1, "score": {"$meta": "vectorSearchScore"},
                }
            },
        ]
        cursor = await self._col().aggregate(pipeline)
        try:
            return [doc async for doc in cursor]
        finally:
            await cursor.close()