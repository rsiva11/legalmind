"""Idempotent MongoDB index creation for LegalMind collections."""

from __future__ import annotations

import logging

from app.config import get_settings
from app.database.mongodb import get_database

logger = logging.getLogger(__name__)


async def ensure_indexes() -> None:
    settings = get_settings()
    db = get_database()

    await db[settings.users_collection].create_index("email", unique=True)
    await db[settings.documents_collection].create_index([("owner_id", 1), ("created_at", -1)])
    await db[settings.reviews_collection].create_index([("status", 1), ("created_at", 1)])
    await db[settings.reviews_collection].create_index("document_id")

    chats_col = getattr(settings, "chats_collection", "chats")
    await db[chats_col].create_index([("owner_id", 1), ("updated_at", -1)])

    audits_col = getattr(settings, "audits_collection", "audit_logs")
    await db[audits_col].create_index([("created_at", -1)])
    await db[audits_col].create_index("action")
    await db[audits_col].create_index("resource_id")

    logger.info("MongoDB indexes ensured")