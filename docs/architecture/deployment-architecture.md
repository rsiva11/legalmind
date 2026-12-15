# Deployment architecture

The validated submission deployment is a **local testing environment**, not a public cloud release. The Compose project is `legalmind` and the configuration is `compose.demo.yml`. The optional `docker-compose.yml` configuration is named `legalmind-monitoring` and is intended only for monitoring a host-run backend; it is not needed for the full application.

```mermaid
flowchart LR
    B[Browser] -->|127.0.0.1:8080| N[Nginx / React]
    N -->|Internal HTTP 8000| A[Single FastAPI backend]
    A -->|Vector search and records| M[(Existing MongoDB)]
    A -->|HTTPS| G[Groq API]
    A -->|OTLP HTTP 4318| J[Jaeger memory storage]
    A -->|Query 16686| J
    P[Prometheus] -->|Authenticated /metrics scrape| A
    B -->|127.0.0.1:16688| J
    A --> U[Bind-mounted upload directory]
    A --> C[Model cache volume]
```

| Service | Networking and storage |
| --- | --- |
| Frontend | Loopback 8080 to Nginx 8080; same-origin `/api/` proxy |
| Backend | Docker-only 8000; one Uvicorn instance; existing private `backend/.env` |
| MongoDB | Existing deployment with vector search; not provisioned by demo Compose |
| Jaeger | OTLP 4318 and query 16686 internally; loopback 16688; in-memory traces |
| Prometheus | Internal 9090; persistent volume; 7-day retention |
| Uploads/rules/models | Bind-mounted uploads and read-only rules/knowledge; named model-cache volume |

The demo uses the validated Python 3.14 image and runtime dependency snapshot. The frontend is built using the existing package lock. Linux images and transitive packages must be separately audited for commercial use. Keep monitoring endpoints private. The `demo-jaeger-data` volume declaration remains unused by the memory-backed service; retain old data unless explicitly authorized to remove it.

Operational commands and troubleshooting are in [DEMO.md](../../deployment/DEMO.md). Stop the local backend before using the same database from Docker. Avoid `down -v`. Do not scale backend replicas without distributed admission/orphan recovery. A public deployment requires a separate hardened production configuration, HTTPS, approved rules, backups, supported tracing and release gates.

The current application containers run non-root with read-only root
filesystems, explicit writable mounts and dropped capabilities. Raw
metrics use a dedicated file-mounted bearer credential. The optional
local Atlas overlay uses a separate project and database. The optional
Kubernetes staging reference uses internal services, one backend,
exclusive CSI claims and externally provisioned secrets. See
[Docker standard](../../deployment/DOCKER.md),
[monitoring](../../deployment/MONITORING.md) and
[Kubernetes](../../deployment/kubernetes/README.md).
