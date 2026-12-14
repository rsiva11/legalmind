from app.config import get_settings
from app.database.mongodb import get_database


def _col():
    return get_database()[get_settings().documents_collection]


def _rename(doc: dict) -> dict:
    doc["document_id"] = doc.pop("_id")
    return doc


class MongoDocumentStore:
    """Stores document records as plain dicts. The document id is the primary key."""

    async def create(self, doc: dict) -> None:
        body = {k: v for k, v in doc.items() if k != "document_id"}
        body["_id"] = doc["document_id"]
        await _col().insert_one(body)

    async def get(self, document_id: str) -> dict | None:
        doc = await _col().find_one({"_id": document_id})
        return _rename(doc) if doc else None

    async def update(self, document_id: str, fields: dict) -> bool:
        result = await _col().update_one({"_id": document_id}, {"$set": fields})
        return result.matched_count == 1

    async def list_documents(self, owner_id: str, limit: int) -> list[dict]:
        """List one authenticated owner's documents; never perform a global scan."""
        if not isinstance(owner_id, str) or not owner_id:
            raise ValueError("Document owner is required")
        query = {"owner_id": owner_id}
        cursor = _col().find(query).sort("created_at", -1).limit(limit)
        return [_rename(d) async for d in cursor]

    async def delete(self, document_id: str) -> bool:
        result = await _col().delete_one({"_id": document_id})
        return result.deleted_count == 1

    async def fail_orphans(self, finished_at: str) -> int:
        """Documents left unfinished by a previous process can never complete."""
        result = await _col().update_many(
            {"status": {"$in": ["uploaded", "processing"]}},
            {"$set": {"status": "failed", "error_code": "server_restarted",
                      "updated_at": finished_at, "processed_at": finished_at}},
        )
        return result.modified_count