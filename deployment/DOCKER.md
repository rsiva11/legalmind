# Docker deployment standard

## Canonical files

| File | Responsibility |
| --- | --- |
| deployment/Dockerfile.backend | Single-worker FastAPI runtime, pinned direct dependencies, non-root UID 10001 |
| deployment/Dockerfile.frontend | Locked npm build and non-root Nginx runtime (UID 101) |
| deployment/nginx.conf | SPA routing, same-origin API gateway, Docker DNS re-resolution, diagnostics protection |
| deployment/Dockerfile.backend.dockerignore | Allowlisted backend build context |
| deployment/Dockerfile.frontend.dockerignore | Allowlisted frontend build context |
| deployment/requirements.demo.txt | Existing tested direct runtime dependency versions |
| compose.demo.yml | Local full-stack orchestration |
| compose.mongodb.local.yml | Optional isolated local Atlas deployment |
| docker-compose.yml | Optional standalone host-backend monitoring |

The old demonstration-specific Dockerfiles, ignore files and Nginx server
configuration are superseded by the canonical files. The empty generic
monitoring file is removed; the two active Prometheus scrape configurations
remain separate because their targets differ.

## Network and storage

The browser connects to http://127.0.0.1:8080. Docker forwards host port 8080
to frontend port 8080. Nginx routes /api/ and /health to backend:8000
using Docker's embedded DNS resolver (127.0.0.11). No backend or Prometheus
port is published by the full stack. Diagnostic paths stay blocked at the
gateway. Jaeger UI remains available on loopback port 16688.
Nginx does not retry failed upstream requests.

The application images use read-only root filesystems, dropped Linux
capabilities, no-new-privileges and writable /tmp. Backend upload and model
cache mounts are intentionally writable; policy/knowledge mounts remain
read-only. No database, upload or named volume migration is required.
This stack still permits backend outbound access for MongoDB, Groq and
embedding model downloads.

## Apply and verify

The optional cross-platform launcher (`python manage.py up`) performs
the same startup with configuration and conflict checks. See
[STARTUP.md](STARTUP.md).

Finish running jobs before rebuilding. From the project root:

```powershell
python manage.py init-monitoring
docker compose -p legalmind -f compose.demo.yml config --quiet
docker compose -p legalmind -f compose.demo.yml up -d --build --wait --wait-timeout 600
docker compose -p legalmind -f compose.demo.yml ps
docker compose -p legalmind -f compose.demo.yml exec -T frontend nginx -t
Invoke-RestMethod http://127.0.0.1:8080/health
```

The frontend healthcheck verifies static UI and proxied backend health.
Check that /metrics, /health/details, /openapi.json and /api/v1/dev
return 404 through the browser gateway. Internal Prometheus scraping
must authenticate using the dedicated file-mounted scraper credential.
Run `python manage.py verify` to confirm the actual Prometheus target is healthy.
See [monitoring access controls](MONITORING.md). Do not use down -v or volume pruning.
The separate Docker validation workflow builds images and tests the
non-root proxy against a synthetic backend without credentials or Groq.

## Production release gates

This remains a localhost-only demonstration deployment. Before exposing
it to customers, validate signed/scanned immutable image digests and
transitive dependencies; replace end-of-life Jaeger; configure approved
production rules, TLS termination, secret delivery, backups/restore,
appropriate resource limits and monitored capacity. The existing CPU model
cache and dependency versions are preserved rather than upgraded blindly.
Multiple backend workers are not supported because the job and TPM
coordination is process-local. Test the production host's UID 10001 volume
permissions and storage capacity. A Docker build alone does not establish
legal accuracy, production security, or runtime availability.

For an optional isolated Kubernetes staging deployment of the same images,
see [the Kubernetes guide](kubernetes/README.md). The Compose stack is
unchanged and should never share an active database with Kubernetes.
