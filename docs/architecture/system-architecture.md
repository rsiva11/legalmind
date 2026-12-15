# System architecture

LegalMind is a modular monolith with asynchronous multi-agent workflows, a browser UI and an external MongoDB/Groq dependency. The verified demo runs a single backend instance. The layers below are a logical view, not independently deployed microservices.

```mermaid
flowchart TB
    UI[React pages and components] --> API[FastAPI routers]
    API --> C[Controllers]
    C --> S[Services and authorization]
    S --> O[Orchestrator and TaskManager]
    O --> A[Contract / Q&A / Legal assistant agents]
    A --> R[RAG and embeddings]
    A --> G[Governed rules and evidence verification]
    A --> L[LLM client, structured output, token limits]
    O --> H[Human review and release projection]
    H --> P[Reports]
    S --> DB[(MongoDB repositories)]
    R --> DB
    O --> DB
    S --> F[Upload storage]
    O --> T[OpenTelemetry / metrics]
```

| Responsibility | Implementation |
| --- | --- |
| Presentation | `frontend/src/pages`, `components`, `api` |
| HTTP registration | `backend/app/main.py`, `api/router.py`, `api/v1/` |
| Request handling | `controllers/`, `schemas/` |
| Business services | `services/`, `business_logic/` |
| Workflow execution | `orchestration/` |
| Intelligence | `agents/`, `llm/`, `knowledge/` |
| Governance | `rule_governance/`, `human_review/`, `guardrails/` |
| Data | `models/`, `database/repositories/`, `ingestion/` |
| Operations | `observability/`, `deployment/` |

Models and schemas define persistence and request/response contracts. Controllers translate requests and service results; services enforce ownership/readiness and coordinate operations. The orchestrator dispatches explicit workflow modes. Repositories isolate storage operations. The LLM client accounts for requests and tokens, and structured generation is validated rather than treated as trusted legal evidence.

Startup establishes database connectivity, validates roles, ensures indexes, initializes services and recovers orphaned tasks before serving traffic. Shutdown releases processing, orchestration, database and telemetry resources. The task manager is single-instance oriented; a distributed queue and leases would be needed for safe horizontal scaling.

See [agent orchestration](agent-orchestration.md), [data flow](data-flow.md), [security](security-architecture.md) and [deployment](deployment-architecture.md).

## Logical layer inventory

| Layer | Code and responsibility |
| --- | --- |
| 1. Presentation | frontend/src/pages, components, context and routes |
| 2. Browser API client | frontend/src/api; session and request handling |
| 3. HTTP/API registration | main.py, api/router.py, api/v1 |
| 4. Contracts and controllers | models, schemas, controllers |
| 5. Application services | services, business_logic |
| 6. Workflow orchestration | orchestration; routing, admission, progress |
| 7. Specialized agents | agents; extraction, assessment, research, Q&A, summary, verification |
| 8. Model integration | llm; Groq calls, structured output, token budgets |
| 9. Retrieval and ingestion | knowledge, ingestion; chunks, vectors, evidence |
| 10. Governance and release | rule_governance, guardrails, human_review |
| 11. Persistence | database/repositories, database, upload filesystem |
| 12. Operations | observability, deployment, scripts, CI |

These are logical responsibilities, not 12 independently deployable
services or an assertion of 12 physical tiers. Security and observability
are cross-cutting. The existing architecture diagram above is the maintained
text-based reference.
