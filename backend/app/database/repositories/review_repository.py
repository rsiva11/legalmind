
"""MongoDB persistence for human-review lifecycle operations."""

from app.config import get_settings
from app.database.mongodb import get_database


def _col():
    return get_database()[
        get_settings().reviews_collection
    ]


def _review_document(doc: dict) -> dict:
    """Convert MongoDB identity into the public review identity."""
    return {
        **{
            key: value
            for key, value in doc.items()
            if key != "_id"
        },
        "review_id": doc["_id"],
    }


class MongoReviewStore:
    """Persistent review storage with atomic decision updates."""

    async def create_if_absent(
        self,
        review_id: str,
        doc: dict,
    ) -> bool:
        body = {
            key: value
            for key, value in doc.items()
            if key not in {"review_id", "_id"}
        }

        result = await _col().update_one(
            {"_id": review_id},
            {"$setOnInsert": body},
            upsert=True,
        )

        return result.upserted_id is not None

    async def get(
        self,
        review_id: str,
    ) -> dict | None:
        doc = await _col().find_one(
            {"_id": review_id}
        )

        if doc is None:
            return None

        return _review_document(doc)

    async def list_pending(
        self,
        limit: int,
    ) -> list[dict]:
        """High-priority reviews first, then oldest first."""

        if limit <= 0:
            return []

        cursor = (
            _col()
            .find({"status": "pending"})
            .sort([
                ("priority", 1),
                ("created_at", 1),
                ("_id", 1),
            ])
            .limit(limit)
        )

        return [
            _review_document(doc)
            async for doc in cursor
        ]

    async def decide_if_pending(
        self,
        review_id: str,
        fields: dict,
        event: dict,
    ) -> bool:
        """Atomically persist a decision and its audit event."""

        result = await _col().update_one(
            {
                "_id": review_id,
                "status": "pending",
            },
            {
                "$set": fields,
                "$push": {
                    "events": event,
                },
            },
        )

        return result.modified_count == 1

    async def escalate_if_pending(
        self,
        review_id: str,
        fields: dict,
        event: dict,
    ) -> bool:
        """Atomically escalate an eligible pending review."""

        result = await _col().update_one(
            {
                "_id": review_id,
                "status": "pending",
                "level": "reviewer",
            },
            {
                "$set": fields,
                "$push": {
                    "events": event,
                },
            },
        )

        return result.modified_count == 1

    async def delete_by_document(
        self,
        document_id: str,
    ) -> int:
        """Remove reviews associated with a deleted document."""

        result = await _col().delete_many(
            {"document_id": document_id}
        )

        return result.deleted_count
