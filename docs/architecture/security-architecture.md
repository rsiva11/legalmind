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

The demo uses `APP_ENV=testing`, disables development API keys and endpoints, and binds only the frontend and Jaeger UI to loopback. Nginx blocks `/metrics`, `/health/details`, API docs/OpenAPI and development routes at its public-facing location; authenticated operational API endpoints remain available to authorized roles. The database and Groq connection are external to the browser. Keep `.env` credentials out of Git, frontend builds and logs.

Production requires approved rule metadata and validation of the recorded approver. The example rules are for testing only. Do not weaken release, verification or ownership checks to make a demonstration appear complete.

Outstanding hardening: TLS, trusted proxy policy, secure secret lifecycle, login throttling, bcrypt 72-byte password truncation migration, token/session storage review (the current browser stores bearer tokens in localStorage), independent authorization/security testing, Linux image/dependency scanning, data retention, external model privacy review and backup/restore testing. Jaeger v1 is end-of-life and must be replaced for a supported commercial release. No claim of regulatory certification is made.
