"""Offline vector index readiness and non-destructive provisioning checks."""
import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.database.search_indexes import SearchIndexSpec, SearchIndexError, is_ready, ensure_search_index

SPEC = SearchIndexSpec("chunks", "test_index", 384, ("document_id", "metadata.clause_types"))


def index(status="READY", queryable=True, definition=None):
    return {"name": SPEC.name, "type": "vectorSearch", "status": status,
            "queryable": queryable,
            "latestDefinition": SPEC.definition if definition is None else definition}


@pytest.mark.parametrize("status,queryable,expected", [
    ("READY", True, True), ("READY", False, False),
    ("BUILDING", True, False), ("PENDING", False, False),
])
def test_readiness_requires_ready_and_queryable(status, queryable, expected):
    assert is_ready(index(status, queryable), SPEC) is expected


@pytest.mark.parametrize("status", ["FAILED", "STALE", "DELETING"])
def test_unhealthy_index_rejected(status):
    with pytest.raises(SearchIndexError):
        is_ready(index(status), SPEC)


@pytest.mark.parametrize("field,value", [
    ("numDimensions", 768), ("similarity", "dotProduct"),
])
def test_definition_drift_rejected(field, value):
    definition = SPEC.definition
    definition["fields"][0][field] = value
    with pytest.raises(SearchIndexError, match="Incompatible"):
        is_ready(index(definition=definition), SPEC)


def test_required_filter_missing():
    definition = SPEC.definition
    definition["fields"].pop()
    with pytest.raises(SearchIndexError, match="Incompatible"):
        is_ready(index(definition=definition), SPEC)


class Cursor:
    def __init__(self, items):
        self.items = items
        self.closed = False

    def __aiter__(self):
        async def iterate():
            for item in self.items:
                yield item
        return iterate()

    async def close(self):
        self.closed = True


def database(items):
    db = MagicMock()
    col = db.__getitem__.return_value
    db.list_collection_names = AsyncMock(return_value=[SPEC.collection])
    db.create_collection = AsyncMock()
    col.create_search_index = AsyncMock()
    col.drop_search_index = AsyncMock()
    col.update_search_index = AsyncMock()
    cursor = Cursor(items)
    col.list_search_indexes = AsyncMock(return_value=cursor)
    return db, col, cursor


def test_ready_existing_index_is_not_recreated():
    db, col, cursor = database([index()])
    asyncio.run(ensure_search_index(db, SPEC, timeout_seconds=1))
    col.create_search_index.assert_not_awaited()
    col.drop_search_index.assert_not_awaited()
    col.update_search_index.assert_not_awaited()
    assert cursor.closed


def test_check_only_never_creates_missing_index():
    db, col, cursor = database([])
    with pytest.raises(SearchIndexError, match="Missing vector index"):
        asyncio.run(ensure_search_index(db, SPEC, timeout_seconds=1, check_only=True))
    col.create_search_index.assert_not_awaited()
    db.create_collection.assert_not_awaited()
    assert cursor.closed


def test_creation_waits_until_index_ready(monkeypatch):
    db, col, _ = database([])
    cursors = [Cursor([]), Cursor([index()])]
    col.list_search_indexes.side_effect = cursors
    monkeypatch.setattr("app.database.search_indexes.asyncio.sleep", AsyncMock())
    asyncio.run(ensure_search_index(db, SPEC, timeout_seconds=1))
    col.create_search_index.assert_awaited_once()
    assert all(cursor.closed for cursor in cursors)


def test_incompatible_index_never_rebuilt():
    db, col, _ = database([index(definition={"fields": []})])
    with pytest.raises(SearchIndexError, match="Incompatible"):
        asyncio.run(ensure_search_index(db, SPEC, timeout_seconds=1))
    col.create_search_index.assert_not_awaited()
    col.update_search_index.assert_not_awaited()
    col.drop_search_index.assert_not_awaited()
