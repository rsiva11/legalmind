# MongoDB collection reference

Default names are shown. The application uses Pydantic models and repositories;
this is a logical data dictionary, not a server-enforced JSON Schema. MongoDB
automatically supplies its unique _id index. Most business repositories map a
string identifier onto _id and expose a named ID through a public projection.
Document and knowledge chunks use MongoDB-generated IDs.

| Collection | Identity / relations | Important stored fields |
| --- | --- | --- |
| users | _id = user_id | email, full_name, role, password_hash, is_active, created_at, session_version |
| documents | _id = document_id; owner_id references users | original_filename, extension, size_bytes, sha256, status, error_code, page_count, chunk_count, withheld_count, needs_review, created_at, updated_at, processed_at |
| chunks | generated _id; document_id references documents | chunk_index, page_number, text, metadata, embedding |
| knowledge_chunks | generated _id; source_id references source manifest | source_sha256, jurisdiction, chunk_index, page_number, text, embedding |
| jobs | _id = job_id; initiator_id references users; optional document_id | workflow, active_dedupe_key, trace_id, status, created_at, started_at, finished_at, failed_step, result |
| reviews | _id = review_id = job_id; optional document_id | workflow, status, priority, level, codes, reasons, created_at, decided_at, reviewer_id, note, replacement_text, events |
| chats | _id = session_id; owner_id references users; optional document_id | title, turns, created_at, updated_at; turns contain job_id, mode, question, created_at |
| audit_logs | _id = audit_id | action, actor_id, actor_role, resource_type, resource_id, status, trace_id, metadata, created_at |

## Ownership and projection

User records store bcrypt password hashes; the public UserResponse omits
the hash and session version. The service checks activation and current
role/session version when validating a JWT. Document lists use owner_id.
The document vector search filters by document_id after service-level
authorization, and validates retrieved document identity. Chunks are not
a separate independently authorized document API. Chat reads, appends and
deletes require the authenticated owner. An admin is not automatically an
owner of every document or chat.

Job.result stores the internal WorkflowState, including agent steps, findings,
warnings and rule provenance. The raw in-memory WorkflowState.question is
excluded from serialization; question_masked may be persisted. However,
ChatService stores the actual trimmed chat question and a title derived from
it, so chat records remain sensitive. Live progress on Job is transient.
ReleasedResult is a separate public projection, never the complete raw job.
Reviews contain restricted decisions and explanatory metadata; notes and
replacement text may be visible in released outputs where applicable.
Audit metadata is intended for non-sensitive counts and codes, not source
documents, prompts, credentials or raw model responses.

## State and indexes

Document states: uploaded, processing, ready, failed.
Job states: queued, running, completed, failed, timed_out.
Review states: pending, approved, rejected, modified.
Review priority: high or normal; level: reviewer or senior (review level,
not additional account roles).

Ordinary indexes installed by database/indexes.py:

| Collection | Fields and direction | Constraint |
| --- | --- | --- |
| users | email ascending | unique |
| documents | owner_id ascending, created_at descending | owner-scoped listing |
| reviews | status ascending, created_at ascending | pending review lookup |
| reviews | document_id ascending | associated review cleanup |
| jobs | active_dedupe_key ascending | unique partial index, string values only |
| chats | owner_id ascending, updated_at descending | owner-scoped listing |
| audit_logs | created_at descending | recent events |
| audit_logs | action ascending | filter |
| audit_logs | resource_id ascending | filter |

Only active equivalent full-analysis jobs carry the active deduplication key.
The repository releases it when the job reaches a terminal state. This
index is not a distributed worker lease. Vector index definitions and
database initialization are described in [database design](database-design.md).

## Implementation mapping

- Users, documents, jobs, reviews, audits: backend/app/database/repositories.
- Document vectors: backend/app/knowledge/vector_store.py.
- Legal knowledge: backend/app/knowledge/knowledge_store.py and knowledge_ingestion.py.
- Chat persistence: backend/app/services/chat_service.py.
- Internal records: backend/app/models; workflow Job and WorkflowState:
  backend/app/orchestration/task_manager.py and state.py.
- Public DTOs: backend/app/schemas, agent schemas and human_review/release.py.

There are no MongoDB-enforced foreign keys or automatic cascades across these
logical relations. The current application is not a comprehensive data
retention/erasure engine. See [database design](database-design.md) for
deletion boundaries and operational requirements.
