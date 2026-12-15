# LegalMind API specification

Source of truth: `backend/app/api/router.py`, its registered v1 routers,
Pydantic models and application services. This guide describes the current
implemented routes, not proposed endpoints. All examples use synthetic data.
The staging gateway is http://127.0.0.1:8080. Use HTTPS for non-local clients.
For exact schemas generate `create_app().openapi()` locally; interactive
API documentation is disabled outside development and blocked by Nginx.

## Contract operations

Base path: `/api/v1`. Contract operations below require a valid bearer JWT.
Both User and Admin accounts may manage their own documents and analysis jobs;
the Admin role does not bypass personal resource ownership. Administrative
human review uses its dedicated review API and release controls.

## Resource boundaries

The dedicated `/contracts` router is the frontend's contract resource API.
It uses the existing document model, repository and lifecycle services; there
is no separate database collection or duplicated persistence logic.
The `/documents` endpoints and `POST /analysis/jobs` remain supported
for existing clients. Analysis is asynchronous and identified by a job ID.
The contract ID is the existing document ID.

| Method | Path (relative to base) | Successful response |
| --- | --- | --- |
| POST | /contracts/upload | 202 DocumentView |
| GET | /contracts?limit=50 | 200 DocumentView array |
| GET | /contracts/{contract_id} | 200 DocumentView |
| DELETE | /contracts/{contract_id} | 204 empty body |
| POST | /contracts/{contract_id}/analysis | 202 Submission |
| POST | /documents/upload | 202 DocumentView |
| GET | /documents?limit=50 | 200 DocumentView array |
| GET | /documents/{document_id} | 200 DocumentView |
| DELETE | /documents/{document_id} | 204 empty body |
| POST | /analysis/jobs | 202 Submission |
| GET | /analysis/jobs/{job_id} | 200 ReleasedResult |
| GET | /compliance/{job_id} | 200 ComplianceReport |
| GET | /risks/{job_id} | 200 RiskReport |
| GET | /reports/{job_id} | 200 ReleasedResult |
| GET | /reports/{job_id}/markdown | 200 Markdown attachment |
| GET | /reports/{job_id}/pdf | 200 PDF attachment |

## Request and response behavior

Upload uses multipart/form-data with the field `file`. The default allowed
extensions are PDF, DOCX and TXT and the default size limit is 10 MB.
The upload is accepted asynchronously; poll the document GET endpoint until
status is `ready` or `failed`. A failed or processing document cannot be used
for document analysis. Document listing accepts a limit from 1 to 200 (default
50) and is scoped to the current account. Returned DocumentView objects omit
the internal owner ID. Path document and job identifiers are 32 lowercase
hexadecimal characters.

For full analysis, send `POST /contracts/{contract_id}/analysis` with:

```json
{
  "jurisdiction": "IN",
  "contract_type": "service_agreement"
}
```

The contract ID is taken from the URL. Extra fields (including document ID,
actor ID and mode) are rejected; the service always selects full analysis.
Existing clients may instead submit to `POST /analysis/jobs` with:

```json
{
  "document_id": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "mode": "full_analysis",
  "jurisdiction": "IN",
  "contract_type": "service_agreement"
}
```

The document ID above is illustrative. Use an actual ready document owned by
the authenticated account. Jurisdiction and contract type are required for
full analysis. The jurisdiction uses two uppercase letters. Contract type
uses 2–64 lowercase letters, digits or underscores and begins with a letter.
The submission returns the job ID, workflow, reason and notices. Equivalent
active full-analysis requests for the same actor/document revision may reuse
an existing job. The job result exposes release-safe workflow status and
content, not raw internal state. HTTP 200 for a job result does not mean the
report is released. Poll until the workflow reaches a suitable state;
mandatory review and verification are not bypassed by report downloads.

Compliance supports an optional `status` query filter; risk supports an
optional `category` filter. Reports and assessments require an authorized,
released full-analysis result. PDF and Markdown are attachments.

## Common errors

| HTTP status | Meaning |
| --- | --- |
| 400 | Invalid upload or guardrail-blocked request |
| 401 | Missing/invalid JWT or changed account access |
| 403 | Inactive account or insufficient role permission |
| 404 | Missing or unauthorized document/job, or unavailable report |
| 409 | Document processing conflict or report not released |
| 413 | Upload exceeds configured size |
| 415 | Unsupported file extension |
| 422 | Invalid path/query/body or workflow request |
| 503 | Required application/authentication service unavailable |

The application applies no-store caching to API responses. Never use an
administrator account to bypass ownership; use the authorized review workflow.

## Implementation mapping

DocumentRecord / DocumentView / ContractAnalysisRequest -> ContractService
(shared DocumentLifecycleService and AnalysisService) -> ContractController
(shared DocumentController behavior) -> contracts router -> central API router
-> main app.

The existing documents router still uses DocumentLifecycleService and
DocumentController directly.

WorkflowRequest / Submission / ReleasedResult -> AnalysisService and
Orchestrator -> AnalysisController -> analysis router -> central API router.
AssessmentService and ReportApplicationService use the same job ownership
and release checks through their respective controllers and routers.

The API contract regression tests use the registered FastAPI router and
synthetic account/document/job dependencies. Live release smoke tests are
still required for a deployed system.

## Identity and user administration

The public login endpoint returns a bearer JWT and the public account profile.
Supply Authorization: Bearer <access_token> for protected requests. Current
account activation, role and session version are checked against the database.
Only admin and user are valid account roles. Public self-registration and
a server-side logout endpoint are not provided; logout clears the tab session.

| Method | Path (relative to base) | Role | Successful response |
| --- | --- | --- | --- |
| POST | /auth/login | Public | 200 TokenResponse |
| GET | /auth/me | Authenticated | 200 UserResponse |
| GET | /users?limit=50 | Admin | 200 UserResponse array |
| POST | /users | Admin | 201 UserResponse |
| PATCH | /users/{user_id}/role | Admin | 200 UserResponse |
| POST | /users/{user_id}/reset-password | Admin | 204 empty |
| DELETE | /users/{user_id} | Admin | 204 empty |

Login accepts email and password. TokenResponse contains access_token,
token_type, expires_in_minutes and user. Never log or export actual tokens.
UserResponse omits password_hash and session_version. User creation accepts
email, full_name, password and role (default user). Role update accepts role
and optional is_active; password reset accepts password. New passwords must
be at least 8 characters and no more than 72 UTF-8 bytes. User listing accepts
1–200 items (default 50). Role changes and password resets increment the
session version. Account deletion is not a full personal-data erasure process.

## Legal assistant and document Q&A

| Method | Path | Successful response |
| --- | --- | --- |
| POST | /chat/ask | 202 ChatAskResponse |
| GET | /chat/sessions?limit=50 | 200 ChatSessionSummary array |
| GET | /chat/sessions/{session_id} | 200 ChatSessionDetail |
| DELETE | /chat/sessions/{session_id} | 204 empty |

All four routes require User or Admin JWT and account ownership. Send
question (1–2000 characters; nonblank), optionally document_id and session_id.
With a ready owned document, the mode is document_qa; otherwise legal_question.
For a new conversation omit session_id. An existing conversation cannot be
moved to another document (409). The returned session_id, job_id, mode and
status identify the queued work. Poll the job endpoint or retrieve the
conversation; each turn's result is projected through release authorization.
Session listing accepts 1–200 items (default 50). Deleting a chat session
does not delete all associated persisted jobs.

## Human review

All routes require an Admin JWT; dedicated review access is distinct from
personal document/job ownership. Review IDs equal job IDs.

| Method | Path | Successful response |
| --- | --- | --- |
| GET | /review/queue | 200 Review array |
| GET | /review/overdue | 200 Review array |
| POST | /review/escalate-overdue | 200 Review array |
| GET | /review/{review_id} | 200 ReviewDetail |
| POST | /review/{review_id}/decision | 200 Review |
| POST | /review/{review_id}/escalate | 200 Review |

Queue and overdue lists accept limit 1–200 (default 50). ReviewDetail
contains review, brief, optional restricted job information and
allowed_decisions. A decision accepts decision (approve, reject, modify),
optional note (maximum 2000 characters) and optional replacement_text
(maximum 3000 characters). Rejection requires a note of at least 10
characters. Modification requires at least 20 characters of replacement text
and is allowed only for full_analysis. Other workflows allow approve or
reject. Do not send replacement text for other decisions. Escalation accepts
an optional code (default manual_escalation, maximum 60 characters).
Decisions are atomic for pending reviews. Approval does not override the
verification/release safeguards.

Internal job statuses are queued, running, completed, failed and timed_out.
Public ReleasedResult statuses are running, failed, pending_review,
rejected and released. Clients must distinguish these two state models:
completed computation does not imply release.

## Audit and observability

All endpoints in this section are Admin-only GET operations under /api/v1.

| Path | Response / filters |
| --- | --- |
| /audit | AuditEvent array; action, resource_id, limit, optional window |
| /observability/health | SystemHealthReport |
| /observability/metrics | Runtime metric snapshot |
| /observability/costs | Estimated cost and usage data; optional window |
| /observability/alerts | Alert array |
| /observability/trace | Current trace diagnostic |
| /observability/traces | Recent retained traces; limit and optional window |
| /observability/history/metrics | Historical metrics; required window |
| /observability/history/traces | Retained historical trace summaries; required window and limit |
| /observability/traces/{trace_id} | Restricted trace waterfall |
| /observability/performance/jobs/{job_id} | JobPerformanceReport for an authorized job |

Audit limits are 1–200 (default 50); action length is at most 80,
resource_id at most 100. Trace list limits are 1–100 (default 30).
A window is two timezone-aware timestamps, start and end, with start
strictly before end and duration at most 60 days. For example,
start=2026-12-14T00:00:00Z&end=2026-12-15T00:00:00Z. Supply both
or neither for optional windows. Database history uses a start-inclusive,
end-exclusive interval. The trace retention window may be shorter than the
requested interval; missing historical traces do not imply no activity.
The job performance endpoint additionally checks job authorization.
Cost values are estimates, not provider invoices.

## Infrastructure endpoints (outside /api/v1)

| Method | Path | Access and response |
| --- | --- | --- |
| GET | /health | Public; 200 healthy or 503 degraded |
| GET | /health/details | Admin JWT; detailed diagnostics |
| GET | /metrics | Dedicated machine bearer token; Prometheus exposition |
| GET | /docs, /redoc, /openapi.json | Host development only |

Nginx blocks the last three categories of diagnostic routes. A user JWT
cannot substitute for the Prometheus scraper credential. A missing scraper
configuration fails closed. See [monitoring controls](../../deployment/MONITORING.md).

Development diagnostics are registered only when APP_ENV=development and
ENABLE_DEV_ENDPOINTS=true: POST /api/v1/dev/flagged-job (201 SeededJob)
and GET /api/v1/dev/jobs/{job_id} (200 Job). They require the restricted
development administrator dependency, not public access. Do not enable them
against real customer data.

## Schema discovery and validation

From a configured backend Python environment, run:

```powershell
python -c "import json; from app.main import create_app; print(json.dumps(create_app().openapi(), indent=2))"
```

This generates the schema locally without starting application lifespan.
It does not contain the private environment values. Development routes are
conditional; raw metrics are intentionally excluded from OpenAPI. Schema
declarations alone do not prove runtime authorization or valid provider
responses. Run the registered-route regression tests and release smoke
suite for the exact revision deployed.
