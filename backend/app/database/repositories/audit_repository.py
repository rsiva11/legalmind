"""MongoDB repository for LegalMind audit trail."""

from datetime import datetime

from app.utils.date_window import date_window_query
from app.config import get_settings
from app.database.mongodb import get_database


def _col():
    col_name = getattr(get_settings(), "audits_collection", "audit_logs")
    return get_database()[col_name]


class MongoAuditStore:
    async def create(self, doc: dict) -> None:
        body = {k: v for k, v in doc.items() if k != "audit_id"}
        body["_id"] = doc["audit_id"]
        await _col().insert_one(body)

    async def list_events(
        self,
        *,
        action: str | None = None,
        resource_id: str | None = None,
        limit: int = 50,
        window: tuple[datetime, datetime] | None = None,
    ) -> list[dict]:
        query: dict = {}
        if action:
            query["action"] = action
        if resource_id:
            query["resource_id"] = resource_id

        if window is not None:
            query.update(date_window_query("created_at", window))
        cursor = _col().find(query).sort([("created_at", -1), ("_id", -1)]).limit(limit)
        docs = [d async for d in cursor]
        for d in docs:
            d["audit_id"] = d.pop("_id")
        return docs