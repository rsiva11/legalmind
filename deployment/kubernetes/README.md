# LegalMind Kubernetes staging deployment

This is an opt-in staging reference for synthetic data, not a live commercial
deployment. The Docker Compose workflow remains unchanged. Kubernetes 1.29+
and a default (or explicitly selected) CSI StorageClass supporting
ReadWriteOncePod and filesystem group permissions are required. The namespace
enforces restricted Pod Security; the cluster must provide DNS and a CNI
implementing NetworkPolicy. Build and scan Linux application images first;
use an accessible private registry and immutable tested digests.

## Architecture

- Frontend Nginx Service (ClusterIP, 8080) -> backend Service (ClusterIP, 8000).
- One FastAPI backend pod, one Uvicorn worker, Recreate updates.
- Dedicated vector-search-capable managed MongoDB with transactions, separate
  staging database and credentials. No MongoDB server or Atlas Local pod is
  created by mongodb.yaml.
- Uploads, model cache and operator-approved rule/knowledge files use separate
  persistent claims. Rule/knowledge files are read-only at runtime.
- Optional supported private OTLP collector/Jaeger and Prometheus are
  provisioned independently. Local trace fallback works without a collector;
  historical trace queries and external metrics scraping require that setup.
- Both app containers run without root, capabilities or service account tokens.
  Backend ingress is limited to frontend and explicitly authorized scraper
  pods in the same namespace. Scrapers have network access to the backend
  port, not just /metrics; restrict who can create or label pods. Backend
  egress is open until cluster-specific destination controls are configured.

The backend is intentionally not horizontally scaled. Recreate avoids
overlapping versions on normal updates, and ReadWriteOncePod prevents
simultaneous mounting of each claim by multiple pods on supported CSI
drivers. These are not distributed job locks. Never run another backend
against the same database, force-delete a running backend pod or increase
replicas. Expect backend downtime during updates.

## 1. Build and provision prerequisites

Build using the canonical Dockerfiles and push your approved images to a
private registry. Use a registry-specific access mechanism if needed.
Prepare a **dedicated** staging database with vector-search index management
and transaction support. Do not use the existing Docker database.

Prepare a private UTF-8 env file outside the repository containing only
MONGODB_URI, GROQ_API_KEY and JWT_SECRET_KEY. Use staging credentials and
a unique strong JWT secret. Kubernetes Secrets are not encrypted merely by
base64 encoding; configure encryption at rest and restrict RBAC. Never print
the Secret or commit the private file.

From the repository root, explicitly confirm the active cluster context:

```powershell
kubectl config current-context
kubectl apply -f deployment/kubernetes/namespace.yaml
kubectl -n legalmind-staging create secret generic legalmind-runtime --from-env-file=PATH_TO_PRIVATE_STAGING_ENV
kubectl -n legalmind-staging apply -f deployment/kubernetes/storage.yaml
```

The secret creation command fails if the Secret already exists; use your
approved secret rotation process rather than overwriting it blindly.
Set a storage class in an overlay before creating claims if no suitable
default exists. A WaitForFirstConsumer storage class may leave claims
Pending until a pod uses them.

## 2. Populate the rule and knowledge volume before starting the backend

The repository contains example rules, not approved production rules, and
the registered legal knowledge PDFs are not tracked. Prepare a complete
synthetic staging data directory with the correct relative layout
(company_policies, risk_rules, rule_registry, legal_knowledge), manifest
hashes and authorized source PDFs. Do not copy production uploads.
Use the loader only for a fresh volume or after the backend has been
scaled to zero and its pod terminated. Pin or approve the loader image too.

```powershell
kubectl apply -f deployment/kubernetes/data-loader.yaml
kubectl -n legalmind-staging wait --for=condition=Ready pod/legalmind-data-loader --timeout=300s
kubectl -n legalmind-staging cp ./data/. legalmind-data-loader:/opt/legalmind/data
kubectl -n legalmind-staging delete pod legalmind-data-loader --wait=true
```

Use a prepared directory instead of ./data if needed. The source must
contain real files, not symlinks (manifest validation checks file integrity).
Copy into a fresh volume; for an existing volume, back it up and use an
operator-reviewed replacement procedure so obsolete files are not silently
retained. The loader is not part of Kustomize and holds no application secrets.
Delete it before backend startup so the exclusive data claim can attach.

## 3. Render and deploy with your approved image references

Create an operator-owned overlay outside tracked project files, with the
base directory as a Kustomize resource and image replacements for
legalmind-backend and legalmind-frontend (newName plus digest).
Alternatively render the base to a private file and replace the two
placeholder image references with approved registry image digests before
applying. The following renders the base for inspection, not deployment:

```powershell
kubectl kustomize deployment/kubernetes
# Apply the operator-reviewed overlay (not the unmodified placeholder base).
kubectl apply -k PATH_TO_STAGING_OVERLAY
kubectl -n legalmind-staging rollout status deployment/legalmind-backend --timeout=1200s
kubectl -n legalmind-staging rollout status deployment/legalmind-frontend --timeout=300s
kubectl -n legalmind-staging get pods,services,pvc
kubectl -n legalmind-staging port-forward --address 127.0.0.1 service/frontend 8080:8080
```

Access http://127.0.0.1:8080. Stop the local Compose frontend first if the
host port is occupied. The frontend uses a runtime transformation of the
canonical Nginx config to resolve the stable backend ClusterIP Service
instead of Docker's embedded resolver. If the backend Service itself is
deleted and recreated with another IP, restart the frontend.

Provision the first staging administrator interactively only for a fresh
database:

```powershell
kubectl -n legalmind-staging exec -it deployment/legalmind-backend -- python -m app.bootstrap_admin
kubectl -n legalmind-staging exec deployment/legalmind-backend -- python -m app.database.initialize --check
```

Index initialization does not ingest legal knowledge; use the existing
knowledge ingestion command from a trusted operator environment connected
to the same staging database and the matching approved knowledge files.
Run the release smoke test against the forwarded frontend using synthetic
accounts. Confirm private diagnostics return 404 through Nginx and verify
internal metrics and trace export if configured.

## Optional authenticated Prometheus scraping

The backend mounts an optional Kubernetes Secret named legalmind-metrics at
/run/secrets/monitoring, with key token. Provision a separate random 64-character
lowercase hexadecimal credential through your approved secret manager, then
mount the same credential read-only into the authorized scraper pod and set
Prometheus authorization.type to Bearer and authorization.credentials_file
to its mounted token path. The raw endpoint fails closed until the secret is
available. Do not put the token in ConfigMaps, command arguments or Git.
Limit scraper RBAC and network access; use a private encrypted transport
where required. The admin dashboard does not require the scraper credential.

## 4. Updates, rollback and release gates

Finish active analyses before updates. Keep the backend at one replica.
Apply the reviewed overlay with updated immutable image digests. The
backend readiness probe checks database availability; TCP liveness avoids
restarting it solely because MongoDB is unavailable. Startup probes allow
initialization time. Resource requests/limits and storage sizes are
starting estimates, not benchmarked capacity targets. Liveness does not
prove complete workflow health.

To stop compute without deleting claims:

```powershell
kubectl -n legalmind-staging scale deployment/legalmind-frontend --replicas=0
kubectl -n legalmind-staging scale deployment/legalmind-backend --replicas=0
```

Never delete the namespace or PVCs as a routine shutdown. Backup uploads,
external MongoDB and rule/knowledge data together; validate restores.
A Deployment rollback does not roll back data or secrets. Do not roll
back incompatible database schemas without a tested recovery plan.

Production still requires approved rule governance (APP_ENV=production),
TLS and authenticated ingress, registry signing/scanning, secret
management, egress controls, backup/restore validation, supported
persistent observability, performance and legal accuracy validation.
Example rules are not authorized for production. High availability
requires shared job admission/recovery and distributed quota coordination.
