import asyncio
import io
import re

import pytest
from fastapi import HTTPException, UploadFile

from document_fixture import ID_A, ID_B, ID_C, FakeDocumentStore, FakeVectors, make_record
from app.config import get_settings
from app.core.security import Actor
from app.services.document_service import DocumentAccessError, DocumentService

USER = Actor(actor_id="dev-user", role="user")
OTHER = Actor(actor_id="other-user", role="user")
REVIEWER = Actor(actor_id="dev-reviewer", role="reviewer")
CONTENT = b"1. Term. One year.\n"


class StubProcessor:
    def __init__(self):
        self.started = []

    def start(self, document_id):
        self.started.append(document_id)


def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "upload_dir", str(tmp_path))
    store, vectors, processor = FakeDocumentStore(), FakeVectors(), StubProcessor()
    return store, vectors, processor, DocumentService(store, processor, vectors)


def upload(service, actor=USER, name="contract.txt", data=CONTENT):
    return asyncio.run(service.upload(UploadFile(file=io.BytesIO(data), filename=name), actor))


def put(store, document_id=ID_A, **kw):
    store.docs[document_id] = make_record(document_id, **kw).model_dump(mode="json")


def files(tmp_path):
    return sorted(p.name for p in tmp_path.iterdir())


def refused(coro):
    with pytest.raises(DocumentAccessError) as exc:
        asyncio.run(coro)
    return exc.value.status, exc.value.message


def test_upload_registers_the_document_and_starts_processing(tmp_path, monkeypatch):
    store, _, processor, service = setup(tmp_path, monkeypatch)
    rec = upload(service)
    assert re.fullmatch(r"[a-f0-9]{32}", rec.document_id)
    assert (rec.status, rec.owner_id, rec.original_filename, rec.extension) == (
        "uploaded", "dev-user", "contract.txt", ".txt",
    )
    assert rec.size_bytes == len(CONTENT) and len(rec.sha256) == 64
    assert store.docs[rec.document_id]["owner_id"] == "dev-user" and processor.started == [rec.document_id]
    assert files(tmp_path) == [f"{rec.document_id}.txt"]


def test_invalid_uploads_are_rejected_before_anything_is_stored(tmp_path, monkeypatch):
    store, _, processor, service = setup(tmp_path, monkeypatch)
    for name, data, status in (("picture.png", b"x", 415), ("fake.pdf", b"not a pdf", 400), ("empty.txt", b"", 400)):
        with pytest.raises(HTTPException) as exc:
            upload(service, name=name, data=data)
        assert exc.value.status_code == status
    assert store.docs == {} and processor.started == [] and files(tmp_path) == []


def test_a_failed_record_write_removes_the_saved_file(tmp_path, monkeypatch):
    store, _, processor, service = setup(tmp_path, monkeypatch)
    store.fail_create = True
    with pytest.raises(ConnectionError):
        upload(service)
    assert files(tmp_path) == [] and processor.started == []


def test_the_owner_can_get_their_document(tmp_path, monkeypatch):
    store, _, _, service = setup(tmp_path, monkeypatch)
    put(store)
    assert asyncio.run(service.get(ID_A, USER)).document_id == ID_A


def test_other_users_cannot_see_a_document(tmp_path, monkeypatch):
    store, _, _, service = setup(tmp_path, monkeypatch)
    put(store)
    assert refused(service.get(ID_A, OTHER)) == (404, "Document not found")


def test_reviewers_can_see_any_document(tmp_path, monkeypatch):
    store, _, _, service = setup(tmp_path, monkeypatch)
    put(store, owner="someone-else")
    assert asyncio.run(service.get(ID_A, REVIEWER)).owner_id == "someone-else"


def test_an_unknown_document_is_not_found(tmp_path, monkeypatch):
    _, _, _, service = setup(tmp_path, monkeypatch)
    assert refused(service.get(ID_A, USER)) == (404, "Document not found")


def test_list_shows_own_documents_newest_first(tmp_path, monkeypatch):
    store, _, _, service = setup(tmp_path, monkeypatch)
    put(store, ID_A, minutes=1)
    put(store, ID_B, minutes=3)
    put(store, ID_C, minutes=2, owner="other-user")
    ids = lambda records: [r.document_id for r in records]  # noqa: E731
    assert ids(asyncio.run(service.list_documents(USER))) == [ID_B, ID_A]
    assert ids(asyncio.run(service.list_documents(REVIEWER))) == [ID_B, ID_C, ID_A]
    assert ids(asyncio.run(service.list_documents(REVIEWER, limit=2))) == [ID_B, ID_C]


def test_require_ready_accepts_a_ready_document(tmp_path, monkeypatch):
    store, _, _, service = setup(tmp_path, monkeypatch)
    put(store, status="ready")
    assert asyncio.run(service.require_ready(ID_A, USER)).status == "ready"


def test_require_ready_refuses_documents_still_processing(tmp_path, monkeypatch):
    store, _, _, service = setup(tmp_path, monkeypatch)
    for status in ("uploaded", "processing"):
        put(store, status=status)
        assert refused(service.require_ready(ID_A, USER)) == (409, "This document is still being processed")


def test_require_ready_explains_a_failed_document(tmp_path, monkeypatch):
    store, _, _, service = setup(tmp_path, monkeypatch)
    put(store, status="failed", error_code="needs_ocr")
    status, message = refused(service.require_ready(ID_A, USER))
    assert status == 409 and message.startswith("This document could not be processed:") and "scanned" in message


def test_require_ready_hides_other_users_documents(tmp_path, monkeypatch):
    store, _, _, service = setup(tmp_path, monkeypatch)
    put(store, status="ready")
    assert refused(service.require_ready(ID_A, OTHER)) == (404, "Document not found")


def test_delete_removes_chunks_file_and_record(tmp_path, monkeypatch):
    store, vectors, _, service = setup(tmp_path, monkeypatch)
    put(store, status="ready")
    (tmp_path / f"{ID_A}.txt").write_bytes(b"x")
    asyncio.run(service.delete(ID_A, USER))
    assert vectors.deleted == [ID_A] and files(tmp_path) == [] and ID_A not in store.docs


def test_delete_refuses_documents_in_progress(tmp_path, monkeypatch):
    store, vectors, _, service = setup(tmp_path, monkeypatch)
    for status in ("uploaded", "processing"):
        put(store, status=status)
        assert refused(service.delete(ID_A, USER))[0] == 409
    assert vectors.deleted == [] and ID_A in store.docs


def test_delete_hides_other_users_documents(tmp_path, monkeypatch):
    store, vectors, _, service = setup(tmp_path, monkeypatch)
    put(store, status="ready")
    assert refused(service.delete(ID_A, OTHER)) == (404, "Document not found")
    assert vectors.deleted == [] and ID_A in store.docs


def test_delete_works_when_the_file_is_already_gone(tmp_path, monkeypatch):
    store, vectors, _, service = setup(tmp_path, monkeypatch)
    put(store, status="ready")
    asyncio.run(service.delete(ID_A, USER))
    assert vectors.deleted == [ID_A] and ID_A not in store.docs