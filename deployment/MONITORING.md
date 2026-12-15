# Monitoring access control

The application retains the existing administrator observability dashboard,
cost and trace APIs. Prometheus uses a separate machine credential; it is
not an administrator account and must never receive a user's JWT.

| Endpoint | Direct backend | Browser gateway |
| --- | --- | --- |
| /health | Public availability check | Public availability check |
| /health/details | Administrator JWT | Blocked (404) |
| /metrics | Dedicated scraper bearer token | Blocked (404) |
| /api/v1/observability/* | Administrator JWT | Administrator JWT |
| /docs, /redoc, /openapi.json | Development only | Blocked (404) |

No token configuration means the raw endpoint returns 404. An unreadable
or invalid configured credential returns 503. Anonymous and incorrect
credentials return 401 when a valid secret is configured. The authorization
check does not trust client IP, forwarding headers or development keys.
The machine credential cannot authenticate to business or admin routes.

## Docker Compose

For an existing configured stack, finish active jobs and run:

```powershell
python manage.py up
python manage.py verify
```

The launcher generates a random 256-bit hex token if absent and never
replaces an existing credential. Each mode has a different file under
.legalmind-secrets: metrics-external, metrics-local, metrics-host.
Only the backend and Prometheus in the selected full stack receive the
credential through a read-only Compose secret mount. Prometheus uses
authorization.credentials_file; the backend uses METRICS_SCRAPE_TOKEN_FILE.

If invoking Docker Compose directly, initialize the corresponding token first:

```powershell
python manage.py init-monitoring
# Or, for isolated local MongoDB:
python manage.py init-monitoring --mode local
```

The private host directory is excluded from Git and checked by the tracked
secret scanner. On POSIX it must be owner-only (0700); the generated token
file is readable by the non-root container processes (0444) while protected
by the private parent directory. On Windows, protect the directory with
owner-only ACLs and allow the Docker engine to mount its files. Docker
operators and host administrators can still access mounted secrets. Do not
copy these files into images, backups without encryption, or public folders.

## Host-only monitoring

Initialize and start the standalone project using
`python manage.py up --mode monitoring`. Set the host backend's private
backend/.env METRICS_SCRAPE_TOKEN_FILE to the absolute path of
.legalmind-secrets/metrics-host and restart that backend. It must be reachable
from the monitoring container; do not expose the backend to the public
internet. For a host verification (from backend, with its environment):

```powershell
python -m app.observability.check_metrics --prometheus-url http://127.0.0.1:9090 --skip-gateway
```

## Verify and rotate

The full stack's `python manage.py verify` checks health, vector-index
readiness, authenticated internal scraping, denied anonymous diagnostics,
blocked gateway paths, and an UP Prometheus target. It prints no credentials.
It is not a complete security or load test. Directly run the metrics check
inside the backend if troubleshooting:

```powershell
docker compose -p legalmind -f compose.demo.yml exec -T backend python -m app.observability.check_metrics
```

To rotate, finish active jobs, stop the selected stack, remove only that
mode's scraper credential file using your approved secret lifecycle process,
run init-monitoring for that mode, and recreate both backend and Prometheus
containers to remount the new file. For host-only mode restart the host
backend and recreate Prometheus. Keep the directory private and verify
scraping after rotation. Do not delete database or upload volumes.

Jaeger and Prometheus UIs are still operator-local, not authenticated
commercial gateways. This staging configuration uses private HTTP transport;
production requires TLS or an approved encrypted service network, restricted
operator access, managed secret delivery and rotation, and supported
persistent telemetry. Kubernetes has a separate optional scraper secret;
see the Kubernetes guide. The Nginx blocks must remain in place even when
backend authentication is enabled.

## Troubleshooting an existing Docker stack

A healthy backend, ready vector indexes and successful Jaeger export do
not establish successful Prometheus scraping. The metrics probe reports
the exact failing boundary (token readability, local authentication,
gateway restriction, or target health) using fixed messages and status
codes. Internal probe requests bypass environment HTTP proxies.

Finish active jobs before recreating containers. Preserve existing tokens
and all data. If the deployment is using old mounted files or loaded scrape
configuration, initialize the existing credential idempotently and recreate
the relevant services (Jaeger is not recreated):

```powershell
python manage.py init-monitoring
docker compose -p legalmind -f compose.demo.yml up -d --build --force-recreate --no-deps --wait --wait-timeout 600 backend prometheus
docker compose -p legalmind -f compose.demo.yml exec -T backend python -m app.observability.check_metrics
```

Keep frontend and Jaeger running when using the no-deps recovery command.
A missing or unreadable token in either container requires correcting the
private file/mount permissions; do not print the token, disable authentication,
or rotate the token as an initial troubleshooting step. An anonymous metrics
200 or a gateway diagnostic 200 is a security failure, not a reason to
weaken the check. If it still fails, use the fixed FAIL line to identify
the affected service before making further changes.

### File path accidentally created as a directory

If Compose is started before initializing the scraper secret, a missing
file bind source can become a directory. The backend then cannot read a
token and init-monitoring will refuse to replace that directory by default.
For the external stack, finish active jobs and run from the repository root:

```powershell
docker compose -p legalmind -f compose.demo.yml stop backend prometheus
python manage.py init-monitoring --repair-empty-placeholder
if ($LASTEXITCODE -ne 0) { throw "Scraper credential initialization failed; do not restart yet." }
docker compose -p legalmind -f compose.demo.yml up -d --build --force-recreate --no-deps --wait --wait-timeout 600 backend prometheus
docker compose -p legalmind -f compose.demo.yml exec -T backend python -m app.observability.check_metrics
```

The explicit repair removes only the empty directory at the selected mode's
expected token path using a non-recursive operation, then creates a fresh
file exclusively. Existing valid token files are preserved. Nonempty
directories, symlinks, Windows junctions and reparse points are refused.
Do not delete the secret directory recursively. If the placeholder is in
use or contains files, inspect it privately before proceeding. Always
initialize monitoring before the first direct Compose startup.
