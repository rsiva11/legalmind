# Database architecture and operations

## Storage boundaries

LegalMind uses external MongoDB with Vector Search and replica-set or sharded
transaction support. The optional Atlas Local overlay is isolated synthetic
testing only. The default application and Kubernetes staging reference do
not deploy an ordinary MongoDB server as a substitute for vector search.

```mermaid
erDiagram
    USERS ||--o{ DOCUMENTS : owns
    USERS ||--o{ JOBS : initiates
    USERS ||--o{ CHATS : owns
    DOCUMENTS ||--o{ CHUNKS : contains
    DOCUMENTS o|--o{ JOBS : relates_to
    DOCUMENTS o|--o{ CHATS : scopes
    JOBS ||--o| REVIEWS : may_require
    CHATS ||--o{ CHAT_TURNS : embeds
    JOBS ||--o{ CHAT_TURNS : referenced_by
    KNOWLEDGE_SOURCES ||--o{ KNOWLEDGE_CHUNKS : supplies
```

These are application relationships, not SQL tables or enforced MongoDB
foreign keys. CHAT_TURNS are embedded in chat documents and KNOWLEDGE_SOURCES
are entries in an operator-maintained manifest, not separate collections.
Audit events reference resources by type and identifier.

Original contract files live in UPLOAD_DIR as document_id plus extension;
the document record keeps the original filename, content hash, owner and
processing state. Rules and the rule registry remain YAML files, not
MongoDB collections. Legal source PDFs and their manifest are also files;
indexed knowledge chunks are persisted separately. Model weights reside
in a model cache. Protect and back up each persistent data category.
See [collection dictionary](collections.md).

## Vector search

Default model BAAI/bge-small-en-v1.5, 384-dimensional normalized embeddings.
Both search indexes use cosine similarity and the embedding vector field.

| Collection | Search index | Required filter fields |
| --- | --- | --- |
| chunks | chunk_vector_index | document_id, metadata.clause_types |
| knowledge_chunks | knowledge_vector_index | source_id, jurisdiction |

Names and dimensions derive from app/config.py. Document retrieval scopes
search by document ID and checks returned identity. Legal knowledge retrieval
is scoped to eligible manifest source IDs; source hashes, jurisdiction and
publisher terms must be reviewed. The manifest terms_verified flag records an
operator assertion, not independently verified legal permission.

Changing the embedding model or dimension requires an explicit coordinated
re-embedding and index migration; never mix incompatible embeddings.
Search indexes are eventually consistent. Startup readiness of a vector
index does not guarantee that newly inserted chunks are searchable.
Document ingestion performs its own bounded search probe before marking
a document ready. Knowledge source replacement uses a transaction.

## Initialization and migration

Startup checks database topology/connectivity, validates existing account
roles, initializes ordinary indexes and creates only missing vector
indexes, then waits for compatible READY/queryable definitions. The total
database initialization deadline defaults to 180 seconds. Conflicting or
unhealthy indexes fail readiness rather than being dropped automatically.

Use the configured environment and authorized database only:

```powershell
docker compose -p legalmind -f compose.demo.yml exec -T backend python -m app.database.initialize --check
```

The check-only path validates vector index metadata, not all ordinary
indexes or real semantic retrieval. For authorized host initialization,
run python scripts/setup_database.py; use python scripts/create_indexes.py
--check for the read-only vector metadata check. No synthetic accounts
are seeded automatically. Provision the initial admin interactively.
Knowledge ingestion is a separate operation: review the manifest and
source files, then use the existing scripts/ingest_knowledge.py workflow.

Use the explicit legacy user-role migration tool only after reviewing the
existing roles and taking a backup; do not treat it as an automatic startup
migration. Historical records may contain ISO date strings and BSON date
values. The date-window query converts both types and rejects malformed dates
from its matching interval; large history queries need measured index/query
performance. No automatic bulk timestamp rewrite is performed.

## Consistency, deletion and recovery

The single-process job manager records durable workflow status but queue
execution and quota coordination are process-local. On startup unfinished
documents and queued/running orphan jobs are marked failed. Do not run
multiple backends against the same database. Document reprocessing clears
old chunks before storing new ones; partial failures attempt cleanup.
Document deletion rejects in-progress ingestion, removes chunks, the
original file and document record, and invokes associated review cleanup.
The operations span database and filesystem and are not one distributed
transaction. Jobs, chats, audit events and backups are not automatically
purged by that deletion. Chat deletion removes the owner's session, not
its jobs. User deletion removes an account record, not every related
record. These limitations require an explicit retention/erasure design
before customer data is used.

## Operational release requirements

Use database credentials scoped to the application database and required
collection, index and search-index operations. Keep credentials in approved
private storage, TLS validation enabled and access restricted. Separate test
and production databases, credentials, uploads and model caches.
Back up the database and upload files with a consistent recovery point;
also preserve the exact rule registry/source snapshots and embedding model
identity needed to reproduce findings. Verify restoration in an isolated
environment. No automatic backup, point-in-time recovery policy, encrypted
filesystem policy, data-retention schedule or disaster-recovery SLA is
established by this repository. Those are operator and organizational
release gates.

See [MongoDB infrastructure](../../deployment/MONGODB.md),
[security architecture](../architecture/security-architecture.md) and
[deployment architecture](../architecture/deployment-architecture.md).
