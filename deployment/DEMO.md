# LegalMind local Docker demonstration

This is a localhost-only submission/demo stack, not an internet-facing production release.
It deliberately uses APP_ENV=testing to permit existing example governed rules, disables
both development API keys and development endpoints, and does not expose backend, Jaeger,
or Prometheus ports. It retains JWT, evidence verification and human review. It assumes
that backend/.env references the dedicated, already validated test database and that
MongoDB has the required vector-search capability. Do not run it on customer data.

Stop the existing Uvicorn process before starting this stack against the same database.
Do not run multiple backend workers or instances against that database: orphan recovery
is not distributed. Stop any unfinished analysis jobs before shutdown.

    docker compose -p legalmind-demo -f compose.demo.yml config --quiet
    docker compose -p legalmind-demo -f compose.demo.yml up -d --build --wait --wait-timeout 600
    docker compose -p legalmind-demo -f compose.demo.yml ps

Open http://127.0.0.1:8080 and use your existing test accounts.
Health: http://127.0.0.1:8080/health
If startup fails: docker compose -p legalmind-demo -f compose.demo.yml logs --tail=80 backend
Stop: docker compose -p legalmind-demo -f compose.demo.yml down
Do not use `down -v` if you want to retain the model cache and observability data.

If MongoDB is hosted on the Windows host rather than remotely, localhost in the container
is not the Windows host. Use a Docker-accessible database URI, typically host.docker.internal
for a suitable local service, and verify vector-search support. Keep the URI private.
If the existing UPLOAD_DIR is not backend/uploads, set LM_DEMO_UPLOAD_DIR in the shell to
its resolved directory before launching. Custom data directories require mount adjustments.

The dependency snapshot pins direct packages to the tested local Python environment.
Linux wheels and transitive dependency resolution must be verified by the actual Docker
build. Images use mutable tags; digest pinning, full Linux locking, vulnerability scans,
TLS, a real approved rule registry, external backups, login throttling, load testing and
legal-accuracy validation are still required for public/commercial production.
