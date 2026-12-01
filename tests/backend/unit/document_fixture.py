import json
from datetime import datetime, timedelta, timezone

from app.models.contract import DocumentRecord

T0 = datetime(2026, 11, 25, 10, 0, tzinfo=timezone.utc)
ID_A, ID_B, ID_C = "a" * 32, "b" * 32, "c" * 32


class FakeDocumentStore:
    """In-memory document store. Proves every stored record is JSON-safe."""

    def __init__(self):
        self.docs: dict[str, dict] = {}
        self.fail_create = False

    async def create(self, doc):
        if self.fail_create:
            raise ConnectionError("store down")
        self.docs[doc["document_id"]] = json.loads(json.dumps(doc))

    async def get(self, document_id):
        doc = self.docs.get(document_id)
        return json.loads(json.dumps(doc)) if doc else None

    async def update(self, document_id, fields):
        doc = self.docs.get(document_id)
        if doc is None:
            return False
        doc.update(json.loads(json.dumps(fields)))
        return True

    async def list_documents(self, owner_id, limit):
        docs = [d for d in self.docs.values() if owner_id is None or d["owner_id"] == owner_id]
        docs.sort(key=lambda d: d["created_at"], reverse=True)
        return [json.loads(json.dumps(d)) for d in docs[:limit]]

    async def delete(self, document_id):
        return self.docs.pop(document_id, None) is not None

    async def fail_orphans(self, finished_at):
        count = 0
        for d in self.docs.values():
            if d["status"] in ("uploaded", "processing"):
                d.update(status="failed", error_code="server_restarted", updated_at=finished_at,
                         processed_at=finished_at)
                count += 1
        return count


class FakeVectors:
    """Stand-in for the vector store: add_chunks, delete_document and search."""

    def __init__(self, searchable=True, fail_add=False):
        self.chunks: dict[str, list] = {}
        self.deleted: list[str] = []
        self.searches = 0
        self.searchable, self.fail_add = searchable, fail_add

    async def add_chunks(self, document_id, chunks, vectors):
        if self.fail_add:
            raise ConnectionError("db down")
        self.chunks[document_id] = list(zip(chunks, vectors))
        return len(chunks)

    async def delete_document(self, document_id):
        self.deleted.append(document_id)
        return len(self.chunks.pop(document_id, []))

    async def search(self, query_vector, document_id, limit=5):
        self.searches += 1
        return [{"document_id": document_id}] if self.searchable and document_id in self.chunks else []


def fake_embed(texts):
    return [[float(len(t) % 7), 1.0, 0.0, 0.5] for t in texts]


def make_record(document_id=ID_A, *, owner="dev-user", status="uploaded", extension=".txt", minutes=0, **kw):
    at = T0 + timedelta(minutes=minutes)
    base = dict(
        document_id=document_id, owner_id=owner, original_filename="contract.txt", extension=extension,
        size_bytes=40, sha256="0" * 64, status=status, created_at=at, updated_at=at,
    )
    base.update(kw)
    return DocumentRecord(**base)