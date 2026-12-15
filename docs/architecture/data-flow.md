# Data flow and persistence

```mermaid
sequenceDiagram
    actor User
    participant API as FastAPI
    participant DB as MongoDB
    participant RAG as Ingestion/Retrieval
    participant W as Workflow
    participant Review as Review/Release
    User->>API: Login and upload contract
    API->>DB: Persist owner and document metadata
    API->>RAG: Process stored file
    RAG->>DB: Store chunks and embeddings
    User->>API: Submit full analysis with rule scope
    API->>DB: Check ownership/readiness and admit job
    API-->>User: Job ID
    W->>DB: Retrieve authorized evidence
    W->>W: Extract, assess, verify, summarize
    W->>DB: Persist workflow state and usage
    W->>Review: Evaluate escalation and release
    Review->>DB: Persist review if required
    User->>API: Poll job / request report
    API->>Review: Authorize and project release state
    Review-->>User: Held, failed, rejected or released result
```

Uploaded files are stored in the configured upload directory. Ingestion parses supported file types, splits content, applies document guardrails, generates embeddings and writes chunk records. Readiness depends on processing and retrieval availability. The embedding model is BAAI/bge-small-en-v1.5 with 384 dimensions by default. MongoDB must support the configured vector search indexes.

| Logical collection (default) | Purpose |
| --- | --- |
| `users` | Account records, role, status and password hash |
| `documents` | Ownership, file metadata and ingestion state |
| `chunks` | Document-linked passages and vectors |
| `knowledge_chunks` | Legal knowledge passages and vectors |
| `jobs` | Workflow state, timing, usage and active deduplication |
| `reviews` | Review state and decisions |
| `chats` | Owner-scoped conversation records |
| `audit_logs` | Audit events |

Collection names can be configured where supported. Startup ensures application indexes, including unique user email, owner/time indexes and the partial unique active job dedupe index. Rule definitions and registry metadata live in YAML files rather than being inferred from model outputs. Each rule snapshot is integrity checked and selected by jurisdiction, contract type, status and validity.

Raw uploads and vectors can contain sensitive contractual material. Keep them in authorized storage, restrict database access, and implement retention and verified backups before production. Job and audit records are not a substitute for the original contract. Tracing memory is ephemeral in the demo.

The complete field inventory, index definitions, storage relations and
deletion limitations are documented in
[collections](../database/collections.md) and
[database design](../database/database-design.md). Raw in-memory workflow
questions are excluded from WorkflowState serialization, but chat turns
persist the trimmed question; do not assume chat storage is anonymized.
