# LegalMind local Docker demonstration

This is the validated localhost-only submission stack. It uses `APP_ENV=testing` to permit the example governed rules, disables development API keys/endpoints and preserves JWT, evidence verification and human review. Use a dedicated test database and synthetic contracts, never customer data. MongoDB must provide vector-search support. The private `backend/.env` must contain actual operator-provided credentials, and test accounts must already exist.

From the repository root, stop any existing backend using the same database once jobs finish, then run:

```powershell
python manage.py init-monitoring
docker compose -p legalmind -f compose.demo.yml config --quiet
docker compose -p legalmind -f compose.demo.yml up -d --build --wait --wait-timeout 600
docker compose -p legalmind -f compose.demo.yml ps
Invoke-RestMethod http://127.0.0.1:8080/health
Invoke-RestMethod http://127.0.0.1:16688/api/services
```

Open http://127.0.0.1:8080 for the UI and http://127.0.0.1:16688 for Jaeger. FastAPI and Prometheus are not published to the host. The expected basic health status is `ok` with database `up`; Jaeger should list LegalMind after spans are exported.

## Single-command startup

Once the private environment and database are configured, run
`python manage.py up` from the root. Use `python manage.py stop` to
stop the selected project without removing containers or volumes.
See [the cross-platform startup guide](STARTUP.md) for checks, status,
logs and isolated deployment modes.

## Standardized container images

The full stack uses `deployment/Dockerfile.backend`,
`deployment/Dockerfile.frontend` and `deployment/nginx.conf`.
The previous demonstration-specific Dockerfiles and proxy file have been
consolidated into these canonical paths. The Compose filename, project name,
host ports, upload mount and named volumes are unchanged.

The backend remains UID/GID 10001; Nginx runs as UID/GID 101 on internal port
8080. Both application containers use read-only root filesystems, dropped
capabilities, no-new-privileges, bounded local log rotation and writable
temporary storage. The backend retains explicit writable upload and model
cache mounts. The frontend checks both its static UI and proxied backend
health. Ensure the upload directory remains writable by UID 10001 on Linux.

Image defaults preserve the existing Python, Node, Nginx, Jaeger and
Prometheus selections. Operators can set LM_PYTHON_IMAGE, LM_NODE_IMAGE,
LM_NGINX_IMAGE, LM_JAEGER_IMAGE and LM_PROMETHEUS_IMAGE in the private Compose
environment to tested image references, preferably immutable digests.
The defaults still include mutable tags. Jaeger v1 remains end-of-life;
do not treat this stack as a hardened commercial release.

See [Docker deployment standard](DOCKER.md) for build validation and
release requirements.

## Optional local database

The default stack uses external MongoDB. To test without an external database,
follow [the isolated Atlas Local deployment guide](MONGODB.md). It provides
vector search and transactions, keeps existing data unchanged, and uses a
different Compose project. Do not run both full stacks on the same host ports.

## Migrate an existing Docker installation

Docker Compose project names cannot be changed in place. If upgrading an existing installation, finish active analysis jobs and stop any local backend using the same database. From the repository root, inspect the Compose projects first:

```powershell
docker compose ls -a
```

For a first-time migration only, the previous full-stack project used the old application name with a demonstration suffix. The old monitoring-only project used the application name without a suffix. Stop the old full stack, then the old monitoring-only stack if present, before creating the new full stack:

```powershell
$previousProject = 'legalmind' + '-demo'
docker compose -p $previousProject -f compose.demo.yml down
docker compose -p legalmind -f docker-compose.yml down
python manage.py init-monitoring
docker compose -p legalmind -f compose.demo.yml up -d --build --wait --wait-timeout 600
docker compose -p legalmind -f compose.demo.yml ps
Invoke-RestMethod http://127.0.0.1:8080/health
```

Do not run the old monitoring-only shutdown command again after the new full stack is created: both use the same project identity during the migration. For subsequent operations use the full-stack configuration shown above. If either shutdown fails, resolve the error before starting the replacement.

No `down -v`, volume pruning, or database deletion is required. Keep the same private backend environment, MongoDB database, and upload bind mount. The new project creates its own named cache and Prometheus volumes; the old named volumes remain on disk, but their contents are not automatically migrated. Jaeger memory traces are lost on restart. Back up any monitoring data you need before migrating.

## Optional standalone monitoring for local development

The full stack already includes both Jaeger and Prometheus. Do not start a second monitoring stack for normal Docker operation. To monitor a backend running directly on the host instead, use the separate project:

```powershell
python manage.py init-monitoring --mode monitoring
docker compose -p legalmind-monitoring -f docker-compose.yml up -d
docker compose -p legalmind-monitoring -f docker-compose.yml down
```

Set the host backend's private METRICS_SCRAPE_TOKEN_FILE to the absolute path of .legalmind-secrets/metrics-host, then restart the host backend. See [monitoring access controls](MONITORING.md).

The standalone project scrapes the host backend on port 8000 and exposes Jaeger on loopback ports 16687/4318 and Prometheus on loopback port 9090. It has separate named volumes and does not replace the full application's internal monitoring.

## Verify end-to-end Jaeger connectivity

Host ports are not interchangeable with Docker service ports:

| Backend execution mode | OTLP HTTP base | Jaeger query base | Browser UI |
| --- | --- | --- | --- |
| Host with standalone monitoring | http://127.0.0.1:4318 | http://127.0.0.1:16687 | http://127.0.0.1:16687 |
| Full Docker stack | http://jaeger:4318 | http://jaeger:16686 | http://127.0.0.1:16688 |

Compose environment entries override private dotenv values. Do not change the
Docker query URL to localhost or a published host port. For host execution,
set the host-mode values in the private backend environment and start the
standalone monitoring project.

After the backend is healthy, verify the actual export and query path with a
new health-request trace. This probe prints no configuration values or span
payloads, does not require login, and makes no LLM calls.

```powershell
# Full Docker stack, from repository root:
docker compose -p legalmind -f compose.demo.yml exec -T backend python -m app.observability.check_connectivity
# Host backend, from backend directory:
python -m app.observability.check_connectivity
```

A successful probe proves a fresh backend trace reached Jaeger and was retrieved
using the backend's effective query URL. Failure exits nonzero. If telemetry is
unavailable, the application keeps its existing memory-only trace fallback;
this is degraded observability, not proof of retained trace history. The probe
does not test historical retention or constitute a commercial production gate
by itself.

## Live smoke test

Use the existing backend Python environment with httpx installed. Set credentials only for dedicated test accounts in the current PowerShell session:

```powershell
cd backend
foreach ($role in @("USER", "OTHER", "ADMIN")) {
    $email = Read-Host "$role email"
    $password = Read-Host "$role password" -AsSecureString
    $credential = [PSCredential]::new($email, $password)
    [Environment]::SetEnvironmentVariable("LM_SMOKE_${role}_EMAIL", $email)
    [Environment]::SetEnvironmentVariable("LM_SMOKE_${role}_PASSWORD", $credential.GetNetworkCredential().Password)
}
Remove-Variable credential, password, email -ErrorAction SilentlyContinue
# Non-document-writing account and authorization preflight:
python ../scripts/release_smoke.py --base-url http://127.0.0.1:8080 --gateway --confirm-staging --preflight-only
# Run only with synthetic data and after approving the test scope:
python ../scripts/release_smoke.py --base-url http://127.0.0.1:8080 --gateway --confirm-staging --approve-synthetic-review --timeout 600
```

Approval is restricted to the smoke test's synthetic jobs. Without the approval flag, a pending review stops the script and prints its job ID; a new run creates new records rather than resuming the original job. See [release validation](../docs/release/phase-9-validation.md) for deployment checks and evidence. Use `--cleanup` only if you want the script to delete its created sessions and document after a successful run; it is not a full database cleanup. Remove credential environment variables or close the terminal afterward.

## Troubleshooting

```powershell
# From the repository root
docker compose -p legalmind -f compose.demo.yml logs --tail 80 backend
docker compose -p legalmind -f compose.demo.yml logs --tail 50 jaeger
```

The previous Badger-backed Jaeger configuration failed with `/badger/key: permission denied`. The corrected compose file uses in-memory storage and retains the existing volume declaration without mounting it. Recreate only Jaeger when changing its configuration:

```powershell
docker compose -p legalmind -f compose.demo.yml up -d --no-deps --force-recreate jaeger
```

Traces are lost on Jaeger restart; existing database records and uploads are separate. Jaeger v1 is end-of-life; migrate to a supported version for production.

If MongoDB is on the Windows host, use a Docker-reachable URI (typically `host.docker.internal` for an appropriate host service), not container localhost. Adjust `LM_DEMO_UPLOAD_DIR` and mounts if using custom paths. Never publish the MongoDB URI or credentials.

## Shutdown

From the root, after jobs finish:

```powershell
docker compose -p legalmind -f compose.demo.yml down
```

Do not use `down -v` unless intentional deletion of named volumes is authorized. Maintain one backend process against the test database; orphan recovery is not distributed. For commercial release, complete approved rule governance, legal accuracy, performance, TLS, image scanning, persistent supported tracing and backup validation.
