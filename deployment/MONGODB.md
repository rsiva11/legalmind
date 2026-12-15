# MongoDB infrastructure

LegalMind requires a MongoDB deployment with MongoDB Vector Search, search-index
management, and replica-set or sharded transactions. A successful database ping
alone does not establish vector-search readiness. Both document chunks and
legal knowledge use vector indexes; legal knowledge replacement uses transactions.

## Choose a deployment mode

| Mode | Database | Intended use |
| --- | --- | --- |
| Default `compose.demo.yml` | Operator-configured MongoDB URI | Existing installations and demonstrations |
| Optional `compose.mongodb.local.yml` overlay | Official Atlas Local 8.0 series, single-node replica set | Isolated synthetic-data testing |
| Commercial deployment | Managed Atlas or separately validated supported infrastructure | Production after security, availability and restore validation |

The local Atlas image is not a production database. It includes the search
process and a built-in health check. See the [official Atlas Local Docker
documentation](https://www.mongodb.com/docs/atlas/cli/current/atlas-cli-deploy-docker/).
The overlay uses a separate project, database, JWT secret, named database
volumes and upload directory. It intentionally does not migrate or copy existing
data. Never use customer data in this mode.

## Existing external MongoDB (unchanged)

Keep the valid private `backend/.env`. Set the URI, database name, Groq key
and JWT signing secret. Use a network-reachable URI; container localhost is
not the host. For managed deployments, configure TLS, restricted network access
and an application account scoped to the selected database with the required
collection/index/search-index permissions. Do not disable certificate validation
to bypass connection failures. Keep backup, restore and rotation procedures
under the database operator's control.

```powershell
python manage.py init-monitoring
docker compose -p legalmind -f compose.demo.yml up -d --build --wait --wait-timeout 600
```

## Optional local MongoDB

First finish any running jobs. The two full stacks publish the same frontend and
Jaeger host ports, so stop the existing full stack (without deleting volumes)
before starting the isolated local stack:

```powershell
docker compose -p legalmind -f compose.demo.yml stop
```

Keep `backend/.env` with a valid Groq key. The overlay overrides the database
URI, database name and JWT secret. Generate a separate private Compose
environment file once from the repository root (exclusive creation prevents
overwriting existing credentials):

```powershell
python -c "import secrets; from pathlib import Path; p=Path('.env.mongodb-local'); f=p.open('x', encoding='utf-8'); f.write('LM_LOCAL_MONGODB_PASSWORD='+secrets.token_hex(32)+'\nLM_LOCAL_JWT_SECRET='+secrets.token_hex(32)+'\n'); f.close()"
```

Keep this file private. The local database password must be URL-safe (the
generated hex password is). Do not print the resolved Compose configuration.
Docker operators can inspect container environment values. The local
application deliberately uses the bootstrap database administrator credentials
for this isolated development-only deployment; a production database must use
a dedicated least-privilege application account. No database host port is exposed.

```powershell
python manage.py init-monitoring --mode local
docker compose --env-file .env.mongodb-local -p legalmind-local -f compose.demo.yml -f compose.mongodb.local.yml config --quiet
docker compose --env-file .env.mongodb-local -p legalmind-local -f compose.demo.yml -f compose.mongodb.local.yml up -d --build --wait --wait-timeout 600
docker compose --env-file .env.mongodb-local -p legalmind-local -f compose.demo.yml -f compose.mongodb.local.yml exec backend python -m app.bootstrap_admin
```

After the private local configuration is created, the same isolated stack
can be managed using `python manage.py up --mode local` and
`python manage.py stop --mode local`. See [STARTUP.md](STARTUP.md).

Provision an administrator only for a fresh database. Use the browser at
http://127.0.0.1:8080 and create synthetic test users. Do not reuse production
passwords. The local database, configuration and search data persist in
separate named volumes; uploads are under `backend/uploads-local`.
Do not change the bootstrap password file on an existing volume and expect
MongoDB credentials to rotate automatically.

## Validation and shutdown

```powershell
Invoke-RestMethod http://127.0.0.1:8080/health
docker compose --env-file .env.mongodb-local -p legalmind-local -f compose.demo.yml -f compose.mongodb.local.yml ps
docker compose --env-file .env.mongodb-local -p legalmind-local -f compose.demo.yml -f compose.mongodb.local.yml down
```

Use the existing release smoke test with synthetic accounts and documents.
Verify upload, document retrieval, analysis and legal knowledge search.
Application startup now creates missing indexes and waits for both required
vector indexes to report READY and queryable with compatible definitions.
The default total initialization deadline is 180 seconds; adjust
DATABASE_INIT_TIMEOUT_SECONDS for large existing collections. A healthy
backend indicates that the startup index checks passed, not that all newly
inserted data has already been indexed.

For operator-driven initialization (no records are seeded or deleted):

```powershell
# From the repository root, for the host-configured database:
python scripts/setup_database.py
# Read-only vector-index readiness check:
python scripts/create_indexes.py --check
# From the running Docker backend, using its effective database settings:
docker compose -p legalmind -f compose.demo.yml exec -T backend python -m app.database.initialize --check
```

The host scripts load backend/.env. For an isolated local Docker database use
its exact Compose project, overlay and private environment file instead.
A mismatched existing index is reported, not automatically dropped or updated.
Have the database operator review the definition and plan a controlled index
migration before retrying. A fresh index may continue building after the
application's bounded wait expires; rerun the check later. The read-only
check verifies vector index metadata, not all ordinary B-tree indexes or
actual retrieval quality. Initial administrator creation remains a separate,
interactive operator action via app.bootstrap_admin; seed_data.py delegates
to it only with explicit opt-in in development/testing.
Do not use `down -v` or volume pruning. To return to the original deployment,
start the default Compose stack using the original private environment file.

The new local deployment requires Docker resources and image availability.
Before commercial deployment, pin tested image digests, validate live behavior,
configure backups and prove restore procedures.
