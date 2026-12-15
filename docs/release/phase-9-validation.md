# Phase 9 validation record

Recorded 2026-12-15. Baseline reviewed: main commit
983cb0c831b2ec7e645a3ff33754922c7e20500f. Status: latest applicable CI
passed; operator-reported infrastructure probes passed; full live workflow
acceptance and production gates pending.

## Observed GitHub Actions results

The following run conclusions and relevant job logs were inspected.
Path-filtered workflows ran against the latest applicable earlier revision,
not necessarily the exact same commit. These are historical evidence, not
a certification of subsequent changes.

| Workflow | Revision | Observed result |
| --- | --- | --- |
| [Backend](https://github.com/rsiva11/legalmind/actions/runs/49513093639) | 983cb0c | 232 passed in 12.50s; pip check passed |
| [Frontend](https://github.com/rsiva11/legalmind/actions/runs/49508808183) | 81bd846 | 26 passed, zero failed or skipped; Vite build passed |
| [Docker](https://github.com/rsiva11/legalmind/actions/runs/49513093625) | 983cb0c | Compose, image builds, dependency check, non-root proxy and authenticated Prometheus scrape passed |
| [Kubernetes](https://github.com/rsiva11/legalmind/actions/runs/49508001984) | 466193b | Kustomize render and five static checks passed |
| [Startup](https://github.com/rsiva11/legalmind/actions/runs/49513093528) | 983cb0c | 15 passed per Linux, Windows and macOS job |
| [Secret check](https://github.com/rsiva11/legalmind/actions/runs/49513093591) | 983cb0c | Tracked secret scan passed |

Backend count includes offline monitoring, ownership, workflow, startup
and Kubernetes regression tests. Do not sum overlapping suites as distinct
end-to-end tests. The Docker smoke used a synthetic backend, not an actual
MongoDB/Groq workflow. Kubernetes manifest rendering is not live deployment.
The targeted secret scanner does not prove absence of all secrets or remove
previously exposed credentials.

## Current revision changes

The live smoke now tests the canonical contracts endpoints and legacy
compatibility, both user and admin cross-account denial, held report
and assessment access, released assessment identity, chat ownership,
bounded polling, gateway diagnostic blocks and historical time filters.
Preflight-only mode performs health/login/authorization checks without
creating documents or jobs (login may generate audit/telemetry records).
New offline regression tests exercise the smoke helper behaviors.
The Docker CI also contains a real authenticated Prometheus scrape test
against the actual FastAPI metrics route without external dependencies.
The latest applicable CI results above cover these changes, including the
subsequent monitoring probe and explicit empty-secret-placeholder recovery.

## Live staging acceptance

Use a dedicated staging database and synthetic accounts. Confirm existing
jobs have finished and credentials previously exposed in review material
have been rotated privately. From the repository root:

```powershell
git pull origin main
git rev-parse HEAD
python manage.py init-monitoring
docker compose -p legalmind -f compose.demo.yml config --quiet
docker compose -p legalmind -f compose.demo.yml up -d --build --wait --wait-timeout 600
docker compose -p legalmind -f compose.demo.yml ps
docker compose -p legalmind -f compose.demo.yml exec -T frontend nginx -t
docker compose -p legalmind -f compose.demo.yml exec -T backend python -m app.database.initialize --check
docker compose -p legalmind -f compose.demo.yml exec -T backend python -m app.observability.check_metrics
docker compose -p legalmind -f compose.demo.yml exec -T backend python -m app.observability.check_connectivity
```

The operator's usual Compose up command is supported; --wait here is for
the validation run so that probes do not start before container readiness.
Stop at the first failing command. Inspect redacted diagnostics locally.
Do not print the resolved Compose config, private env files or raw tokens.
No volume pruning or database deletion is required.

From backend, with its Python environment and three dedicated test-account
credential pairs set privately as described in [DEMO.md](../../deployment/DEMO.md):

```powershell
python ../scripts/release_smoke.py --base-url http://127.0.0.1:8080 --gateway --confirm-staging --preflight-only
python ../scripts/release_smoke.py --base-url http://127.0.0.1:8080 --gateway --confirm-staging --approve-synthetic-review --timeout 600
```

The approval flag is permitted only for this synthetic test's own jobs in
a dedicated test database. Manual review of actual contracts must not be
automated. Without that flag a held result stops the smoke run for review.
A repeated smoke run creates new synthetic records; it does not resume
the previous run. Use --cleanup only for a successful run's created document
and sessions; associated jobs and audit records are retained.

## Operator-reported infrastructure results

On 15 December, the operator supplied a successful Docker startup, vector
index readiness and fresh Jaeger export/retrieval output. Prometheus first
failed because the backend scraper secret was missing or unreadable. After
the explicit empty-placeholder recovery update, the operator confirmed the
metrics verification passed. This is operator-reported infrastructure
acceptance, not independent confirmation of all live application flows.

## Release gates still requiring evidence

| Gate | Status at baseline review | Required evidence |
| --- | --- | --- |
| Application revision automated tests and image build | Passed | Latest applicable CI above; recheck after application changes |
| Live MongoDB/index metadata and authenticated monitoring | Operator-reported pass | Real semantic retrieval still requires full smoke |
| Real Groq contract analysis, Q&A, assistant, review, export | Pending | Successful synthetic full smoke, with verified output |
| Browser layout, navigation, role UI and real file downloads | Pending | Manual browser acceptance or browser E2E suite |
| Performance and reliability | Pending | Repeat benchmark on approved synthetic fixture set; record completion, latency, token usage, verification and coverage |
| Independent legal accuracy | Pending | Qualified reviewer validates facts, citations, applicable rules and gaps |
| Security and privacy release | Pending | Credential rotation confirmation, updated advisory/image scans, transport/access review, retention and backups |
| Commercial infrastructure | Pending | Production rules, supported tracing, TLS, controlled secrets, restore test and capacity approval |

The previous December 14 local benchmark reported 2/3 completed runs and
124.84-second mean successful latency versus a 60-second target. Do not
claim the target is achieved without a new measured benchmark. Incomplete
risk coverage must remain explicit rather than be altered to satisfy a test.
A passing smoke test does not prove legal correctness or load capacity.

No live staging credentials or Docker engine were available to the reviewing
session. A full live application release PASS is not claimed. See the
[technical lead resubmission](phase-9-resubmission.md) for finding dispositions
and outstanding owner decisions.
