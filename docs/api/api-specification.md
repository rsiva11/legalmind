# LegalMind API specification — contract operations

This section documents the canonical contract API surface. It is not a complete
reference for identity, chat, administration, human review or observability.

Base path: `/api/v1`. All operations below require a valid bearer JWT.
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
