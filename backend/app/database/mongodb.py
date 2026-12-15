"""Shared MongoDB client with bounded, credential-safe startup checks."""
import asyncio
import logging

from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError

from app.config import get_settings

logger = logging.getLogger(__name__)
_client: AsyncMongoClient | None = None


def validate_topology(hello: dict) -> None:
    """Legal knowledge replacement requires multi-document transactions."""
    if not (hello.get("setName") or hello.get("msg") == "isdbgrid"):
        raise RuntimeError(
            "MongoDB must be a replica set or sharded deployment supporting transactions"
        )
    if hello.get("logicalSessionTimeoutMinutes") is None:
        raise RuntimeError("MongoDB deployment does not support logical sessions")


async def connect_to_mongo() -> None:
    """Publish the shared client only after connectivity and topology checks."""
    global _client
    if _client is not None:
        return
    settings = get_settings()
    if not settings.mongodb_uri.strip():
        raise RuntimeError("MONGODB_URI is not configured")
    if not settings.mongodb_db_name.strip():
        raise RuntimeError("MONGODB_DB_NAME is not configured")

    client = None
    connected = False
    try:
        timeout = settings.mongodb_connect_timeout_seconds
        client = AsyncMongoClient(
            settings.mongodb_uri,
            serverSelectionTimeoutMS=int(timeout * 1000),
            connectTimeoutMS=int(timeout * 1000),
        )
        async with asyncio.timeout(timeout):
            await client.admin.command("ping")
            validate_topology(await client.admin.command("hello"))
            # Check access to the configured application database without writing.
            await client[settings.mongodb_db_name].list_collection_names()
        _client = client
        connected = True
    except (PyMongoError, TimeoutError, ValueError) as exc:
        logger.error("MongoDB startup connectivity check failed: %s", type(exc).__name__)
        raise RuntimeError(
            "MongoDB connection failed; verify URI, credentials, network, TLS and database permissions"
        ) from None
    finally:
        if client is not None and not connected:
            try:
                await client.close()
            except Exception as exc:
                logger.warning("MongoDB client cleanup failed: %s", type(exc).__name__)
    logger.info("MongoDB connectivity and transaction topology verified")


async def close_mongo_connection() -> None:
    global _client
    client, _client = _client, None
    if client is not None:
        await client.close()
        logger.info("MongoDB connection closed")


def get_database() -> AsyncDatabase:
    """Used by repositories to access collections."""
    if _client is None:
        raise RuntimeError("MongoDB client is not initialised")
    return _client[get_settings().mongodb_db_name]


async def ping_database() -> bool:
    """Bound health checks and avoid logging driver error text or URIs."""
    if _client is None:
        return False
    try:
        async with asyncio.timeout(min(5.0, get_settings().mongodb_connect_timeout_seconds)):
            await _client.admin.command("ping")
        return True
    except (PyMongoError, TimeoutError) as exc:
        logger.warning("MongoDB ping failed: %s", type(exc).__name__)
        return False
