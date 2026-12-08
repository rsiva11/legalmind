from app.config import get_settings
from app.database.mongodb import get_database


def _col():
    return get_database()[get_settings().reviews_collection]


class MongoReviewStore:
    """Stores reviews as plain dicts. The review id is the primary key."""

    async def create_if_absent(self, review_id: str, doc: dict) -> bool:
        body = {k: v for k, v in doc.items() if k != "review_id"}
        result = await _col().update_one({"_id": review_id}, {"$setOnInsert": body}, upsert=True)
        return result.upserted_id is not None

    async def get(self, review_id: str) -> dict | None:
        doc = await _col().find_one({"_id": review_id})
        if doc is None:
            return None
        doc["review_id"] = doc.pop("_id")
        return doc

    async def list_pending(self, limit: int) -> list[dict]:
        cursor = _col().find({"status": "pending"}).sort("created_at", 1).limit(limit)
        docs = [d async for d in cursor]
        for d in docs:
            d["review_id"] = d.pop("_id")
        return docs

    async def decide_if_pending(self, review_id: str, fields: dict, event: dict) -> bool:
        """One atomic update: it applies only while the status is still 'pending'."""
        result = await _col().update_one(
            {"_id": review_id, "status": "pending"},
            {"$set": fields, "$push": {"events": event}},
        )

    async def escalate_if_pending(self, review_id: str, fields: dict, event: dict) -> bool:
        """One atomic update: escalates only while still pending at reviewer level."""
        result = await _col().update_one(
            {"_id": review_id, "status": "pending", "level": "reviewer"},
            {"$set": fields, "$push": {"events": event}},
        )
        return result.modified_count == 1
    
    async def delete_by_document(self, document_id: str) -> int:
        """Remove pending/orphaned reviews when their source document is deleted."""
        result = await _col().delete_many({"document_id": document_id})
        return result.deleted_count