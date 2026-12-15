# Cross-platform startup and operations

Use Python 3.10+ (standard library only), a Linux-container Docker Engine and
Compose v2.24+. GNU Make is optional. The launcher resolves the repository
root itself and uses explicit project and Compose file paths. It does not
install Docker or Python, provision a database, seed accounts or automatically
stop another deployment. Confirm the active Docker context before running
commands; Docker may target a remote engine.

## Existing installation

Finish active jobs and stop any host Uvicorn or Kubernetes backend using the
same database. Keep the private backend/.env and existing uploads.

```powershell
python manage.py up
```

On macOS/Linux, use python3 if python is unavailable. The command validates
the selected effective Compose configuration without printing secrets, checks
for conflicting running legacy/local full-stack projects, builds and starts
the current legalmind project, waits for container health, then checks the
selected frontend's proxy connection. It preserves existing mounts and
does not silently switch databases. Startup can recreate containers; run it
only after active analyses have finished. The launcher automatically provisions the selected project's scraper credential
on up. A check alone is read-only and requires the credential to exist.
The 600-second default is Compose's
health wait, not an overall image-build timeout.

## Fresh installation

```powershell
python manage.py init-env
# Fill backend/.env privately with the required database, Groq and JWT values.
python manage.py init-monitoring
python manage.py check
python manage.py up
```

init-env creates the blank template exclusively and refuses to overwrite an
existing file. On POSIX the new file is created with owner-only permissions;
on Windows ensure the parent directory has an appropriate private ACL.
Use a dedicated vector-capable test MongoDB and provision accounts using
the existing administrator bootstrap guide. A healthy stack does not prove
legal knowledge ingestion, LLM availability or end-to-end release quality.

## Operator commands

| Python command | Make equivalent | Purpose |
| --- | --- | --- |
| python manage.py init-monitoring | make init-monitoring | Create private scraper credential without replacing it |
| python manage.py check | make check | Configuration/engine/conflict preflight |
| python manage.py up | make up | Build, start and verify readiness |
| python manage.py status | make status | Selected project container state |
| python manage.py logs | make logs | Recent logs (may contain private information) |
| python manage.py logs --follow | make follow | Stream logs until interrupted |
| python manage.py verify | make verify | Frontend/backend health, vector-index metadata and authenticated Prometheus target |
| python manage.py stop | make stop | Stop containers without removing volumes |

Set PYTHON=python3 for Make if required. Use --no-build on up only when
existing images contain the desired revision. Use --wait-timeout for cold
startup (1–3600 seconds), --tail for logs (1–1000). Errors return nonzero
without automatically removing resources. Inspect logs locally; do not
share raw credentials or sensitive document details.

## Other modes

The isolated local MongoDB mode still requires backend/.env with a valid Groq
key and the separate generated .env.mongodb-local file documented in
[MONGODB.md](MONGODB.md). It uses the existing legalmind-local project,
database, JWT secret and upload directory. Stop the external stack explicitly
before switching; both use the same host ports.

```powershell
python manage.py stop
python manage.py up --mode local
python manage.py verify --mode local
python manage.py stop --mode local
```

The optional standalone monitoring project is for a host backend only:

```powershell
python manage.py up --mode monitoring
python manage.py status --mode monitoring
python manage.py stop --mode monitoring
```

Make accepts MODE=local or MODE=monitoring. Configure the host backend's METRICS_SCRAPE_TOKEN_FILE as described in
[MONITORING.md](MONITORING.md). Monitoring startup does not
prove trace export or scraping. Use the existing Jaeger connectivity probe
when the host backend is running. The default full stack already includes
monitoring; it does not need a second monitoring project.

The launcher never invokes down -v, prune, database deletion, credential
rotation or account creation. It cannot detect other backend processes
outside the known Docker projects or verify that two distinct deployments
use different databases. The operator must enforce that separation.
Kubernetes remains an independent, optional staging deployment.
