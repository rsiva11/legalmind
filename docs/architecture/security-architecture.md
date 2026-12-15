# Security architecture

The demo combines authentication, resource authorization, rule governance, evidence validation and release restrictions. These controls were exercised by regression and smoke tests; they do not constitute a penetration test or independent legal validation.

| Boundary | Control |
| --- | --- |
| Account | JWT bearer tokens, bcrypt password hashing, current user/role validation |
| API | Admin/User role checks and resource ownership checks |
| Input | Upload type/size limits, guarded retrieval and prompt-injection screening |
| Rules | Manifest schema, eligible scope, SHA-256 file integrity, production approval checks |
| LLM | Bounded token reservations, retry logic, structured validation and evidence grounding |
| Result | Verification, rule recomputation, authorized human review and release-safe report projection |
| Operations | Audit history, trace IDs and restricted telemetry endpoints |

The demo uses `APP_ENV=testing`, disables development API keys and endpoints, and binds only the frontend and Jaeger UI to loopback. Nginx blocks `/metrics`, `/health/details`, API docs/OpenAPI and development routes at its public-facing location; authenticated operational API endpoints remain available to authorized roles. The database and Groq connection are external to the browser. Raw Prometheus metrics additionally require a dedicated machine bearer credential loaded from a private file; detailed health requires a valid administrator JWT. API documentation routes are disabled outside development. See [monitoring access controls](../../deployment/MONITORING.md). Keep private environment and scraper credentials out of Git, frontend builds and logs.

Production requires approved rule metadata and validation of the recorded approver. The example rules are for testing only. Do not weaken release, verification or ownership checks to make a demonstration appear complete.

Outstanding hardening: TLS, trusted proxy policy, secure secret lifecycle, login throttling, bcrypt 72-byte password truncation migration, token/session storage review (the current browser stores bearer tokens in localStorage), independent authorization/security testing, Linux image/dependency scanning, data retention, external model privacy review and backup/restore testing. Jaeger v1 is end-of-life and must be replaced for a supported commercial release. No claim of regulatory certification is made.

## Development diagnostics

Normal business APIs always require a JWT validated against the current database
account and session version, including when running in development. Synthetic
`X-API-Key` authentication is limited to explicitly enabled development
diagnostic endpoints and cannot authenticate document, account, report or
analysis business APIs.

Keep `ENABLE_DEV_ENDPOINTS=false` and both development key values empty for
ordinary use. Diagnostics require the exact environment `APP_ENV=development`
and explicit opt-in. Use an isolated synthetic database; never enable diagnostics
against customer data. Diagnostic endpoints require an administrator JWT or a
valid diagnostic administrator key. Keys are optional; JWT-only diagnostics are
supported. Outside development, startup rejects enabled diagnostics or populated
development keys. Docker demo overrides remain disabled.
