"""Non-invasive security configuration and declared-route audit.
Run from backend: python ../scripts/audit_security.py
No database connection, network calls, or secret values are printed.
OpenAPI declarations are not a substitute for runtime authorization tests.
"""
from __future__ import annotations
import importlib.metadata as metadata
from pathlib import Path
import sys

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}
PUBLIC_API = {("post", "/api/v1/auth/login")}
REQUIRED_API = PUBLIC_API | {("get", "/api/v1/auth/me"), ("post", "/api/v1/analysis/jobs"),
                             ("get", "/api/v1/analysis/jobs/{job_id}"), ("get", "/health/details")}


def inventory(spec):
    """Classify documented operations, including nested FastAPI routers."""
    schemes = spec.get("components", {}).get("securitySchemes", {})
    bearer = {name for name, value in schemes.items()
              if value.get("type") == "http" and value.get("scheme", "").lower() == "bearer"}
    operations = {}
    for path, item in spec.get("paths", {}).items():
        for method, operation in item.items():
            if method not in METHODS or not isinstance(operation, dict):
                continue
            alternatives = operation.get("security", spec.get("security", []))
            required = bool(alternatives) and all(
                isinstance(option, dict) and bool(bearer.intersection(option))
                for option in alternatives
            )
            operations[(method, path)] = required
    return operations


def main():
    from app.config import get_settings
    from app.core.security import configured_keys
    from app.main import app

    settings = get_settings()
    operations = inventory(app.openapi())
    failures = []
    print("== Declared API authentication (OpenAPI) ==")
    for (method, path), protected in sorted(operations.items(), key=lambda item: (item[0][1], item[0][0])):
        print(f"  {'BEARER' if protected else 'PUBLIC/UNDECLARED'} {method.upper():6} {path}")
        if (path.startswith("/api/v1/") or path == "/health/details") and not protected and (method, path) not in PUBLIC_API:
            failures.append(f"Unexpected missing bearer declaration: {method.upper()} {path}")
    missing = REQUIRED_API - operations.keys()
    if missing:
        failures.append("Missing expected API operations: " + str(sorted(missing)))
    protected_count = sum(operations.values())
    if protected_count == 0:
        failures.append("No protected operations found; inventory is invalid")
    print(f"Documented operations: {len(operations)}; bearer declared: {protected_count}")
    print("== Configuration ==")
    environment = settings.app_env.strip().lower()
    print(f"Environment: {environment}")
    print(f"JWT secret length: {len(settings.jwt_secret_key.strip())}")
    print(f"JWT algorithm: {settings.jwt_algorithm}")
    print(f"JWT lifetime (minutes): {settings.jwt_expire_minutes}")
    if len(settings.jwt_secret_key.strip()) < 32:
        failures.append("JWT secret is too short")
    try:
        settings.validate_development_access()
    except RuntimeError as exc:
        failures.append(str(exc))
    if not settings.development_access_enabled:
        if configured_keys():
            failures.append("Development keys are active while diagnostics are disabled")
        if any(path.startswith("/api/v1/dev/") for _, path in operations):
            failures.append("Development routes are exposed while diagnostics are disabled")
    if ("post", "/api/v1/auth/register") in operations:
        failures.append("Public registration must remain disabled")
    print("== Installed dependency versions ==")
    for name in ("fastapi", "starlette", "filelock", "PyJWT", "bcrypt"):
        try:
            print(f"  {name}: {metadata.version(name)}")
        except metadata.PackageNotFoundError:
            failures.append(f"Missing dependency: {name}")
    if settings.app_env != "development" and any((app.docs_url, app.redoc_url, app.openapi_url)):
        failures.append("API documentation routes are enabled outside development")
    print("== Deployment checks (manual) ==")
    print("Verify the dedicated scrape credential and the gateway diagnostic restrictions; run the metrics probe.")
    print("Review password length/migration, TLS, login throttling, and secret storage.")
    print("Run pip-audit and npm audit separately; this inventory does not query advisory databases.")
    print("OpenAPI declarations do not prove runtime authentication or authorization; run live smoke and regression tests.")
    for failure in failures:
        print("FAIL:", failure)
    print("DECLARATION AUDIT " + ("FAILED" if failures else "PASSED"))
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
