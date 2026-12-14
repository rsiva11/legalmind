"""Account isolation must not depend on administrative role."""
import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.core.security import Actor
from app.database.repositories.contract_repository import MongoDocumentStore
from app.orchestration.orchestrator import Orchestrator
from app.services.document_service import DocumentAccessError, DocumentService


def document(owner):
    now = datetime.now(timezone.utc)
    return dict(document_id="a" * 32, owner_id=owner,
                original_filename="private.pdf", extension=".pdf",
                size_bytes=10, sha256="b" * 64, status="ready",
                created_at=now, updated_at=now)


@pytest.mark.parametrize("owner_role", ["user", "admin"])
@pytest.mark.parametrize("other_role", ["user", "admin"])
def test_document_isolation(owner_role, other_role):
    async def run():
        record = document("alice")
        store = SimpleNamespace(get=AsyncMock(return_value=record),
                                list_documents=AsyncMock(return_value=[record]),
                                delete=AsyncMock())
        vectors = SimpleNamespace(delete_document=AsyncMock())
        service = DocumentService(store, None, vectors)
        owner = Actor(actor_id="alice", role=owner_role)
        other = Actor(actor_id="bob", role=other_role)

        assert (await service.get(record["document_id"], owner)).owner_id == "alice"
        assert len(await service.list_documents(owner)) == 1
        store.list_documents.assert_awaited_with("alice", 50)
        # Defend against an incorrectly scoped repository response too.
        assert await service.list_documents(other) == []
        store.list_documents.assert_awaited_with("bob", 50)
        for operation in (service.get, service.require_ready, service.delete):
            with pytest.raises(DocumentAccessError) as error:
                await operation(record["document_id"], other)
            assert error.value.status == 404
        vectors.delete_document.assert_not_awaited()
        store.delete.assert_not_awaited()

    asyncio.run(run())


@pytest.mark.parametrize("owner_id", [None, ""])
def test_repository_rejects_unscoped_list(owner_id):
    with pytest.raises(ValueError):
        asyncio.run(MongoDocumentStore().list_documents(owner_id, 50))


@pytest.mark.parametrize("workflow", ["document_qa", "full_analysis"])
@pytest.mark.parametrize("role", ["user", "admin"])
def test_job_isolation_and_legacy_cross_account_jobs(workflow, role):
    async def run():
        actor = Actor(actor_id="alice", role=role)
        job = SimpleNamespace(initiator_id="alice",
                              result=SimpleNamespace(initiator_id="alice"),
                              workflow=workflow, document_id="a" * 32)
        tasks = SimpleNamespace(get=AsyncMock(return_value=job))
        documents = SimpleNamespace(get=AsyncMock(return_value=document("alice")))
        orchestrator = Orchestrator(tasks, guardrails=object(), document_store=documents)
        assert await orchestrator.get_authorized_job("job", actor) is job
        other = Actor(actor_id="bob", role=role)
        assert await orchestrator.get_authorized_job("job", other) is None
        documents.get.return_value = document("bob")
        assert await orchestrator.get_authorized_job("job", actor) is None
        documents.get.return_value = None
        assert await orchestrator.get_authorized_job("job", actor) is None

    asyncio.run(run())
