"""Offline tests for MongoDB topology and connection lifecycle."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from pymongo.errors import ConnectionFailure

from app.database import mongodb


@pytest.mark.parametrize("hello", [
    {"setName": "rs0", "logicalSessionTimeoutMinutes": 30},
    {"msg": "isdbgrid", "logicalSessionTimeoutMinutes": 30},
])
def test_transaction_capable_topology(hello):
    mongodb.validate_topology(hello)


@pytest.mark.parametrize("hello", [
    {},
    {"logicalSessionTimeoutMinutes": 30},
    {"setName": "rs0"},
])
def test_unsupported_topology(hello):
    with pytest.raises(RuntimeError):
        mongodb.validate_topology(hello)


def test_failed_connection_is_closed_and_secret_is_not_exposed(monkeypatch):
    client = MagicMock()
    client.admin.command = AsyncMock(side_effect=ConnectionFailure("private diagnostic"))
    client.close = AsyncMock()
    monkeypatch.setattr(mongodb, "_client", None)
    monkeypatch.setattr(mongodb, "AsyncMongoClient", lambda *a, **kw: client)
    monkeypatch.setattr(mongodb, "get_settings", lambda: SimpleNamespace(
        mongodb_uri="mongodb://localhost:27017", mongodb_db_name="test",
        mongodb_connect_timeout_seconds=5,
    ))
    with pytest.raises(RuntimeError, match="MongoDB connection failed") as exc:
        asyncio.run(mongodb.connect_to_mongo())
    assert "private diagnostic" not in str(exc.value)
    assert mongodb._client is None
    client.close.assert_awaited_once()


def test_successful_connection_publishes_client_and_closes(monkeypatch):
    client = MagicMock()
    client.admin.command = AsyncMock(side_effect=[
        {"ok": 1}, {"setName": "rs0", "logicalSessionTimeoutMinutes": 30},
    ])
    client.__getitem__.return_value.list_collection_names = AsyncMock(return_value=[])
    client.close = AsyncMock()
    monkeypatch.setattr(mongodb, "_client", None)
    monkeypatch.setattr(mongodb, "AsyncMongoClient", lambda *a, **kw: client)
    monkeypatch.setattr(mongodb, "get_settings", lambda: SimpleNamespace(
        mongodb_uri="mongodb://localhost:27017", mongodb_db_name="test",
        mongodb_connect_timeout_seconds=5,
    ))

    async def run():
        await mongodb.connect_to_mongo()
        assert mongodb._client is client
        await mongodb.close_mongo_connection()
        assert mongodb._client is None

    asyncio.run(run())
    client.close.assert_awaited_once()
