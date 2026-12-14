# LegalMind local Docker demonstration

This is the validated localhost-only submission stack. It uses `APP_ENV=testing` to permit the example governed rules, disables development API keys/endpoints and preserves JWT, evidence verification and human review. Use a dedicated test database and synthetic contracts, never customer data. MongoDB must provide vector-search support. The private `backend/.env` must contain actual operator-provided credentials, and test accounts must already exist.

From the repository root, stop any existing backend using the same database once jobs finish, then run:

```powershell
docker compose -p legalmind-demo -f compose.demo.yml config --quiet
docker compose -p legalmind-demo -f compose.demo.yml up -d --build --wait --wait-timeout 600
docker compose -p legalmind-demo -f compose.demo.yml ps
Invoke-RestMethod http://127.0.0.1:8080/health
Invoke-RestMethod http://127.0.0.1:16688/api/services
```

Open http://127.0.0.1:8080 for the UI and http://127.0.0.1:16688 for Jaeger. FastAPI and Prometheus are not published to the host. The expected basic health status is `ok` with database `up`; Jaeger should list LegalMind after spans are exported.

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
python ../scripts/release_smoke.py --base-url http://127.0.0.1:8080 --confirm-staging --approve-synthetic-review --timeout 600
```

Approval is restricted to the smoke test's synthetic job. Use `--cleanup` only if you want the script to delete its created sessions and document after a successful run; it is not a full database cleanup. Remove credential environment variables or close the terminal afterward.

## Troubleshooting

```powershell
# From the repository root
docker compose -p legalmind-demo -f compose.demo.yml logs --tail 80 backend
docker compose -p legalmind-demo -f compose.demo.yml logs --tail 50 jaeger
```

The previous Badger-backed Jaeger configuration failed with `/badger/key: permission denied`. The corrected compose file uses in-memory storage and retains the existing volume declaration without mounting it. Recreate only Jaeger when changing its configuration:

```powershell
docker compose -p legalmind-demo -f compose.demo.yml up -d --no-deps --force-recreate jaeger
```

Traces are lost on Jaeger restart; existing database records and uploads are separate. Jaeger v1 is end-of-life; migrate to a supported version for production.

If MongoDB is on the Windows host, use a Docker-reachable URI (typically `host.docker.internal` for an appropriate host service), not container localhost. Adjust `LM_DEMO_UPLOAD_DIR` and mounts if using custom paths. Never publish the MongoDB URI or credentials.

## Shutdown

From the root, after jobs finish:

```powershell
docker compose -p legalmind-demo -f compose.demo.yml down
```

Do not use `down -v` unless intentional deletion of named volumes is authorized. Maintain one backend process against the test database; orphan recovery is not distributed. For commercial release, complete approved rule governance, legal accuracy, performance, TLS, image scanning, persistent supported tracing and backup validation.
