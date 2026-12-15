# LegalMind

**Multi-Agent Contract Intelligence & Compliance System**

LegalMind transforms uploaded contracts into evidence-grounded, plain-English summaries, key facts, risk and compliance assessments, and downloadable reports. It combines retrieval-augmented generation (RAG), governed policy evaluation, verification and human review with operational monitoring.

**Release status:** validated local Docker demonstration (14 December 2026). Not an approved legal-advice system or an internet-facing commercial production release.

## Capabilities

- PDF, DOCX and text upload, guarded document processing and vector indexing.
- Full contract analysis with a live workflow progress interface, evidence references and explicit assessment limitations.
- Document-specific Q&A and a general legal assistant with isolated chat sessions.
- Versioned compliance and risk rules, SHA-256 integrity validation and jurisdiction/contract-type selection.
- Verification, governed recomputation, human-review decisions and release-controlled JSON, PDF and Markdown reports.
- JWT authentication, Admin/User roles, ownership checks, audit history and user administration.
- Observability, trace history, token usage, cost analytics and date-range filters.

## Architecture

```mermaid
flowchart LR
    U[Browser] --> N[React / Nginx]
    N -->|REST / JWT| A[FastAPI]
    A --> W[Workflow orchestration]
    W --> R[Retrieval and rule governance]
    W --> L[Groq LLM]
    R --> M[(MongoDB vector search)]
    A --> M
    W --> H[Verification and human review]
    H --> P[Released reports]
    A --> J[Jaeger]
    T[Prometheus] --> A
```

| Layer | Technology |
| --- | --- |
| Interface | React, Vite, Tailwind CSS, Lucide icons |
| API | Python, FastAPI, Pydantic, Uvicorn |
| Language model | Groq; configured model `openai/gpt-oss-120b` |
| Retrieval | Sentence Transformers, BAAI/bge-small-en-v1.5 (384 dimensions), MongoDB vector search |
| Persistence | MongoDB; filesystem uploads |
| Security | JWT, bcrypt, role and resource authorization, input/output guardrails |
| Reporting | ReportLab, JSON and Markdown |
| Operations | Docker Compose, Nginx, OpenTelemetry, Jaeger, Prometheus |
| Validation | pytest, Node test runner, GitHub Actions, live smoke script |

## Run the validated Docker demonstration

Prerequisites: Docker Desktop with Compose v2, internet access for image/model downloads and Groq, a MongoDB deployment supporting the required vector-search indexes, and a dedicated test database with provisioned accounts. Use two regular users and one administrator for the smoke test. Do not use customer data. Do not run multiple backend instances against the same database.

1. Clone the repository and open its root.

```powershell
git clone https://github.com/rsiva11/legalmind.git
cd legalmind
```

2. Copy `backend/.env.example` to a **private** `backend/.env` and configure your own credentials. Replace any previously exposed credentials before use. See the [credential handling and incident response guide](docs/security/credential-management.md). The following is a template, not a runnable secret configuration:

```dotenv
APP_ENV=testing
MONGODB_URI=
MONGODB_DB_NAME=legalmind_demo
GROQ_API_KEY=
JWT_SECRET_KEY=
GROQ_MODEL=openai/gpt-oss-120b
GROQ_TPM_LIMIT=8000
GROQ_TPM_SAFETY=0.9
LLM_REASONING_EFFORT=low
WORKFLOW_TIMEOUT_SECONDS=600
ENABLE_DEV_ENDPOINTS=false
DEV_USER_API_KEY=
DEV_REVIEWER_API_KEY=
```

Use a cryptographically random JWT secret of at least 32 characters (64 random hex characters is a suitable choice). Set the model TPM limit to the actual provider quota, not an arbitrary throughput target. If MongoDB runs on the host, use a container-reachable URI; container `localhost` is not the Windows host. A standard MongoDB installation without the required vector-search support is insufficient. The demo uses the existing test accounts, not default passwords or automated administrator creation. A fresh database needs administrator provisioning by its authorized operator before review tests can run; public registration is disabled. Administrators create accounts in User management. To provision the first administrator, run `python -m app.bootstrap_admin` from the backend directory using the configured database.

For an existing installation using the previous Docker project name, follow the [one-time migration instructions](deployment/DEMO.md#migrate-an-existing-docker-installation) before starting the stack. The standalone monitoring project is optional and is not required for the full Docker deployment.

3. Stop any local Uvicorn instance using the same database after its jobs finish, then build and start the stack.

```powershell
python manage.py init-monitoring
docker compose -p legalmind -f compose.demo.yml config --quiet
docker compose -p legalmind -f compose.demo.yml up -d --build --wait --wait-timeout 600
docker compose -p legalmind -f compose.demo.yml ps
Invoke-RestMethod http://127.0.0.1:8080/health
```

| Service | Address |
| --- | --- |
| LegalMind | http://127.0.0.1:8080 |
| Basic health | http://127.0.0.1:8080/health |
| Jaeger | http://127.0.0.1:16688 |
| FastAPI and Prometheus | Internal Docker network only |

Jaeger currently uses memory storage. Its traces are lost on restart; MongoDB records and upload files are separate. See [deployment guide](deployment/DEMO.md) for operations and shutdown.

## Single-command startup

After configuring your private backend/.env and stopping other backends
using the same database, start the existing Compose project:

```powershell
python manage.py up
```

Use `python manage.py status`, `python manage.py verify` and
`python manage.py stop` for routine operations. GNU Make is optional
(`make up`, `make stop`). See [the startup guide](deployment/STARTUP.md)
for Windows/Linux/macOS, the local MongoDB mode and monitoring commands.

## Secure operational monitoring

The startup launcher provisions a separate Prometheus scrape credential for
each local deployment. Raw metrics require that machine credential; detailed
health and versioned observability APIs require administrator authentication.
The public readiness endpoint remains available. See
[monitoring access controls](deployment/MONITORING.md).

## Standard Docker deployment files

The full Compose stack now builds from `deployment/Dockerfile.backend`
and `deployment/Dockerfile.frontend`, with one canonical Nginx configuration.
The existing `compose.demo.yml` command and browser URLs remain unchanged.
See [Docker deployment standard](deployment/DOCKER.md) for image security,
validation and production release gates.

## Optional Kubernetes staging deployment

An isolated, single-backend Kubernetes reference is available under
[deployment/kubernetes](deployment/kubernetes/README.md). It uses external
vector-capable MongoDB, operator-provisioned secrets, persistent storage and
private ClusterIP services. It is not required for Docker Compose, and is
not a validated production cluster or horizontally scalable deployment.

## LLM reliability

Provider admission and execution are explicitly bounded. The default FIFO
admission allowance is 65 seconds (covers a normal 60-second TPM window),
each provider attempt is bounded to 30 seconds, and the complete logical
call is bounded to 120 seconds, including retries. Retry windows are
bounded to 60 seconds with at most two retries by default. These limits
are not a latency SLA. See [LLM reliability configuration](docs/architecture/llm-reliability.md).

## Database initialization

On startup LegalMind ensures ordinary MongoDB indexes and both vector indexes
(document and legal knowledge). It waits for compatible, queryable vector
indexes before becoming ready. Existing indexes are never automatically
dropped or rewritten. See [database initialization and infrastructure](deployment/MONGODB.md)
for operator commands and the configurable deadline.

## Optional isolated local MongoDB

The default Docker deployment continues to use the configured external database.
For a self-contained synthetic-data test stack, use the optional Atlas Local
overlay. It includes MongoDB Vector Search and keeps database volumes, uploads
and JWT configuration separate from existing installations.
Follow [MongoDB infrastructure and local deployment](deployment/MONGODB.md).
The local image is for development/testing only, not commercial production.

## Frontend quality assurance

Run the dependency-free Node regression tests and production build:

```powershell
cd frontend
npm ci
npm test
npm run build
```

The tests exercise API request handling, account-session boundaries, contract
upload and analysis, report errors, chat, review requests, time filters and
risk presentation. GitHub Actions runs the same suite. Mocked API tests do
not replace real browser and backend integration testing.

## Contract API boundaries

Contract uploads and lifecycle operations use `/api/v1/contracts`.
Full analysis starts at `POST /api/v1/contracts/{contract_id}/analysis`;
job status, released assessments and exports use the existing analysis,
compliance, risks and reports routes. The previous document routes and
general analysis submission remain backward compatible. Both entry points
share existing document records, authorization and workflow services.
See the [contract API specification](docs/api/api-specification.md)
for request fields, ownership and release controls.

## Demonstration workflow

Sign in as a regular user, upload a synthetic PDF/DOCX/TXT contract, wait until it is ready, select India (`IN`) and Service Agreement (`service_agreement`) and start analysis. Observe the agent progress. If review is required, sign in as the authorized administrator and inspect the evidence and limitations before deciding. Return to the authorized user and view or export the released report. Demonstrate document Q&A, the legal assistant, tracing, analytics and audit history. An incomplete risk assessment is an honest limitation, not a reason to fabricate missing contractual facts.

## Validation

Run local Python commands in the project's configured virtual environment (Python 3.14 was used for the validated Windows demo). The separate GitHub backend workflow currently targets Python 3.12; its Linux dependency resolution and CI results must be checked independently. Runtime Docker dependencies are declared in `deployment/requirements.demo.txt`.

```powershell
cd backend
python -m pip check
python -m pytest ../tests/backend/unit -q --tb=short
python ../scripts/audit_security.py
python ../scripts/check_tracked_secrets.py
cd ../frontend
npm ci
npm test
npm audit --omit=dev
npm run build
```

For live testing, keep the demo running and execute from the backend directory with `httpx` available. Set the three test-account email/password pairs in the current shell without printing them. See [deployment guide](deployment/DEMO.md) for the PowerShell setup.

```powershell
python ../scripts/release_smoke.py --base-url http://127.0.0.1:8080 --gateway --confirm-staging --approve-synthetic-review --timeout 600
```

The approval option is intended only for synthetic smoke-test reviews in the dedicated test database. It does not establish legal accuracy.

The [Phase 9 validation record](docs/release/phase-9-validation.md) records
232 passing backend tests, 26 passing frontend tests, successful Docker CI
including authenticated scraping, and operator-reported local infrastructure
acceptance as of December 15. See the [technical lead resubmission report](docs/release/phase-9-resubmission.md)
for the original review dispositions and remaining release gates.
The earlier local results below are historical, not evidence for the
current release candidate.

| Observed validation on 14 December 2026 | Result |
| --- | --- |
| Backend regression | 53 passed |
| Frontend date-range tests | 2 passed |
| Local and Docker end-to-end smoke | Passed |
| Python dependency advisory scan | No known vulnerabilities reported after filelock update |
| Frontend production dependency scan | 0 vulnerabilities reported |
| Docker frontend/backend and database health | Healthy / connected |
| Jaeger | Running; LegalMind service registered |

These are reported local results, not certification or continuous security guarantees. The three-run performance baseline completed 2/3 jobs with 124.84 s mean successful latency against a 60 s target. Traces showed token admission waits up to 58.34 s. The failed run had `ExtractionUnavailableError`; performance reliability remains open. Pending human review intentionally withholds public findings. The deployed smoke fixture reported risk coverage of 60%, not full coverage. No production SLA, legal accuracy or load-test claim is made.

## Repository guide

```text
backend/app/            API, services, schemas, agents and orchestration
frontend/src/           User interface and API clients
data/                   Rule registry, example rules and knowledge configuration
deployment/             Standard Dockerfiles, reverse proxy, monitoring configuration
scripts/                Release smoke, security audit and benchmark utilities
tests/backend/unit/     Backend regression suite
frontend/tests/         Frontend tests
.github/workflows/      Backend and frontend validation workflows
docs/                   System and operational documentation
```

- [System architecture](docs/architecture/system-architecture.md)
- [Agent orchestration](docs/architecture/agent-orchestration.md)
- [Data flow](docs/architecture/data-flow.md)
- [Security architecture](docs/architecture/security-architecture.md)
- [Deployment architecture](docs/architecture/deployment-architecture.md)
- [Complete API reference](docs/api/api-specification.md)
- [Database design](docs/database/database-design.md)
- [Collection dictionary](docs/database/collections.md)
- [Architecture decision records](docs/decisions/README.md)
- [Release notes (historical demo)](docs/release/v0.1.0-demo.md)
- [Phase 9 technical lead resubmission](docs/release/phase-9-resubmission.md)

## Limitations and production release gates

The registered example policies are not approved legal requirements. The demonstration uses `APP_ENV=testing` with development keys/endpoints disabled. Commercial deployment requires real approved rule sets and legal validation, measured reliability and throughput, HTTPS and secure secret management, authentication hardening (including password length/migration and login throttling), Linux dependency/image scanning and reproducibility, persistent supported tracing (Jaeger v2), backup/restore verification, and a safe scaling strategy. The current backend has process-local admission and orphan recovery; do not scale by simply adding workers. Protect private documents and account data, and review provider data-handling terms before sending real contracts to external models.

LegalMind supports human decision-making. It is not a substitute for qualified legal advice. No open-source license grant is implied unless a license is expressly provided by the repository owner.
