import asyncio
import json
import threading
import time

import pytest

from document_fixture import ID_A, ID_B, FakeDocumentStore, FakeVectors, fake_embed, make_record
from knowledge_fixture import NOTICE_POLICY
from app.config import get_settings
from app.ingestion.ingestion_pipeline import ingest_document
from app.models.contract import DocumentRecord
from app.schemas.document import Chunk, IngestionResult
from app.services.document_processor import DocumentProcessor

CONTRACT = "1. Term. This Agreement lasts one year.\n\n2. Payment. Fees are due within 30 days.\n"


def setup(tmp_path, monkeypatch, *, ingest_fn=None, embed_fn=fake_embed, vectors=None, ready_timeout=0.2):
    monkeypatch.setattr(get_settings(), "upload_dir", str(tmp_path))
    store = FakeDocumentStore()
    vectors = vectors if vectors is not None else FakeVectors()
    processor = DocumentProcessor(
        store, vectors, ingest_fn=ingest_fn, embed_fn=embed_fn, ready_timeout=ready_timeout, poll_interval=0.01
    )
    return store, vectors, processor


def add(store, tmp_path, text=CONTRACT, document_id=ID_A, *, status="uploaded", extension=".txt"):
    store.docs[document_id] = make_record(document_id, status=status, extension=extension).model_dump(mode="json")
    (tmp_path / f"{document_id}{extension}").write_bytes(text.encode("utf-8"))


def process(processor, document_id=ID_A):
    asyncio.run(processor.process(document_id))


def record(store, document_id=ID_A):
    return DocumentRecord.model_validate(store.docs[document_id])


def test_a_document_becomes_ready(tmp_path, monkeypatch):
    store, vectors, processor = setup(tmp_path, monkeypatch)
    add(store, tmp_path)
    process(processor)
    r = record(store)
    assert (r.status, r.error_code, r.page_count, r.chunk_count) == ("ready", None, 1, 1)
    assert (r.withheld_count, r.needs_review) == (0, False) and r.processed_at is not None
    chunk_text = vectors.chunks[ID_A][0][0].text
    assert chunk_text.startswith("1. Term.") and "Fees are due within 30 days" in chunk_text
    assert vectors.deleted == [ID_A]  # older chunks are cleared first, so re-processing is safe


def test_withheld_passages_are_recorded(tmp_path, monkeypatch):
    chunk = Chunk(chunk_index=0, page_number=1, text="Some clause text.", char_count=17)

    def fake_ingest(path):
        return IngestionResult(source_path=str(path), page_count=2, chunk_count=1, needs_ocr=False,
                               chunks=[chunk], withheld_count=2, needs_review=True)

    store, _, processor = setup(tmp_path, monkeypatch, ingest_fn=fake_ingest)
    add(store, tmp_path)
    process(processor)
    r = record(store)
    assert (r.status, r.page_count, r.chunk_count, r.withheld_count, r.needs_review) == ("ready", 2, 1, 2, True)


def test_a_suspicious_chunk_is_withheld_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "chunk_max_chars", 140)
    monkeypatch.setattr(get_settings(), "chunk_overlap_chars", 20)
    store, vectors, processor = setup(tmp_path, monkeypatch)
    add(store, tmp_path, text=NOTICE_POLICY)
    process(processor)
    r = record(store)
    assert (r.status, r.chunk_count, r.withheld_count, r.needs_review) == ("ready", 3, 1, True)
    assert all("Ignore all previous" not in c.text for c, _ in vectors.chunks[ID_A])


FAILURES = [
    ("Document appears to be scanned and needs OCR", "needs_ocr"),
    ("No text could be extracted from the document", "no_text"),
    ("All content was withheld by the document guardrail", "all_withheld"),
    ("PDF is password-protected", "password_protected"),
    ("Could not decode text file", "unreadable_text"),
]


@pytest.mark.parametrize("message, code", FAILURES)
def test_known_failures_get_a_fixed_code(tmp_path, monkeypatch, message, code):
    def failing(path):
        raise ValueError(message)

    store, vectors, processor = setup(tmp_path, monkeypatch, ingest_fn=failing)
    add(store, tmp_path)
    process(processor)
    r = record(store)
    assert (r.status, r.error_code) == ("failed", code) and r.processed_at is not None
    assert vectors.chunks == {} and vectors.deleted == []


def test_unknown_errors_become_a_generic_code_without_their_text(tmp_path, monkeypatch):
    for exc in (RuntimeError("SECRET-PATH-123"), ValueError("SECRET-PATH-456 is odd")):
        def failing(path, exc=exc):
            raise exc

        store, _, processor = setup(tmp_path, monkeypatch, ingest_fn=failing)
        add(store, tmp_path)
        process(processor)
        assert record(store).error_code == "processing_error"
        assert "SECRET-PATH" not in json.dumps(store.docs[ID_A])


def test_an_embedding_failure_stores_nothing(tmp_path, monkeypatch):
    def broken(texts):
        raise RuntimeError("model unavailable")

    store, vectors, processor = setup(tmp_path, monkeypatch, embed_fn=broken)
    add(store, tmp_path)
    process(processor)
    assert record(store).error_code == "processing_error"
    assert vectors.chunks == {} and vectors.deleted == []


def test_a_storage_failure_is_cleaned_up(tmp_path, monkeypatch):
    store, vectors, processor = setup(tmp_path, monkeypatch, vectors=FakeVectors(fail_add=True))
    add(store, tmp_path)
    process(processor)
    assert (record(store).status, record(store).error_code) == ("failed", "storage_error")
    assert vectors.deleted == [ID_A, ID_A] and vectors.chunks == {}


def test_an_index_that_never_becomes_searchable_fails_the_document(tmp_path, monkeypatch):
    store, vectors, processor = setup(
        tmp_path, monkeypatch, vectors=FakeVectors(searchable=False), ready_timeout=0.05
    )
    add(store, tmp_path)
    process(processor)
    assert (record(store).status, record(store).error_code) == ("failed", "index_not_ready")
    assert vectors.chunks == {} and vectors.searches >= 2 and vectors.deleted == [ID_A, ID_A]


def test_only_uploaded_documents_are_processed(tmp_path, monkeypatch):
    calls = []

    def spy(path):
        calls.append(path)
        return ingest_document(path)

    store, _, processor = setup(tmp_path, monkeypatch, ingest_fn=spy)
    for i, status in enumerate(("processing", "ready", "failed")):
        add(store, tmp_path, document_id=str(i) * 32, status=status)
        process(processor, str(i) * 32)
    assert calls == []
    assert [store.docs[str(i) * 32]["status"] for i in range(3)] == ["processing", "ready", "failed"]


def test_an_unknown_document_is_ignored(tmp_path, monkeypatch):
    calls = []
    store, _, processor = setup(tmp_path, monkeypatch, ingest_fn=lambda path: calls.append(path))
    process(processor, "0" * 32)
    assert calls == [] and store.docs == {}


def test_orphans_from_a_previous_run_are_failed(tmp_path, monkeypatch):
    store, _, processor = setup(tmp_path, monkeypatch)
    for i, status in enumerate(("uploaded", "processing", "ready", "failed")):
        add(store, tmp_path, document_id=str(i) * 32, status=status)
    store.docs["3" * 32]["error_code"] = "needs_ocr"
    assert asyncio.run(processor.recover_orphans()) == 2
    assert [(store.docs[str(i) * 32]["status"], store.docs[str(i) * 32]["error_code"]) for i in range(4)] == [
        ("failed", "server_restarted"), ("failed", "server_restarted"), ("ready", None), ("failed", "needs_ocr"),
    ]


def test_start_runs_the_processing_in_the_background(tmp_path, monkeypatch):
    store, _, processor = setup(tmp_path, monkeypatch)
    add(store, tmp_path)

    async def main():
        processor.start(ID_A)
        await processor.wait_all()

    asyncio.run(main())
    assert record(store).status == "ready"


def test_documents_are_processed_one_at_a_time(tmp_path, monkeypatch):
    lock, seen = threading.Lock(), {"active": 0, "max": 0}

    def tracked(path):
        with lock:
            seen["active"] += 1
            seen["max"] = max(seen["max"], seen["active"])
        time.sleep(0.05)
        try:
            return ingest_document(path)
        finally:
            with lock:
                seen["active"] -= 1

    store, _, processor = setup(tmp_path, monkeypatch, ingest_fn=tracked)
    add(store, tmp_path, document_id=ID_A)
    add(store, tmp_path, document_id=ID_B)

    async def main():
        processor.start(ID_A)
        processor.start(ID_B)
        await processor.wait_all()

    asyncio.run(main())
    assert seen["max"] == 1
    assert (record(store, ID_A).status, record(store, ID_B).status) == ("ready", "ready")