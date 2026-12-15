"""Shared database initialization used by application startup and operators."""
from __future__ import annotations

import argparse
import asyncio
import logging

from pymongo.errors import PyMongoError

from app.config import get_settings
from app.database.indexes import ensure_indexes
from app.database.mongodb import connect_to_mongo, close_mongo_connection, get_database
from app.database.search_indexes import (
    SearchIndexError, document_index_spec, knowledge_index_spec, ensure_search_index,
)

logger = logging.getLogger(__name__)


async def initialize_database(*, check_only: bool = False) -> None:
    settings = get_settings()
    timeout = settings.database_init_timeout_seconds
    db = get_database()
    try:
        async with asyncio.timeout(timeout):
            if not check_only:
                await ensure_indexes()
            for spec in (document_index_spec(settings), knowledge_index_spec(settings)):
                await ensure_search_index(db, spec, timeout_seconds=timeout,
                                          check_only=check_only)
    except TimeoutError:
        raise SearchIndexError("Database initialization deadline exceeded") from None
    except PyMongoError as exc:
        logger.error("Database index initialization failed: %s", type(exc).__name__)
        raise SearchIndexError("Database indexes unavailable; verify permissions and existing index definitions") from None


async def run(*, check_only: bool = False) -> None:
    try:
        await connect_to_mongo()
        await initialize_database(check_only=check_only)
    finally:
        await close_mongo_connection()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="Read-only check of required vector index metadata")
    args = parser.parse_args()
    try:
        asyncio.run(run(check_only=args.check))
    except (RuntimeError, ValueError, PyMongoError) as exc:
        # Only controlled initialization errors may include a diagnostic message.
        if isinstance(exc, SearchIndexError):
            print(f"FAIL: {exc}")
        else:
            print(f"FAIL: database configuration or connectivity error ({type(exc).__name__})")
        return 1
    print("PASS: required vector indexes ready" if args.check else
          "PASS: database indexes initialized and vector indexes ready")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
