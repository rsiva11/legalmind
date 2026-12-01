"""Security audit. Prints routes, request fields, setting names and code lines. Never prints secret values.

Run from the backend folder:
    python ../scripts/audit_security.py
"""
import importlib.metadata as metadata
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from app.config import get_settings  # noqa: E402
from app.main import app  # noqa: E402

LONG_LITERAL = re.compile(r"""(["'])[^"'\n]{16,}\1""")
AUTH_NAME = re.compile(r"actor|user|auth|role|token|jwt|bearer", re.I)
AUTH_LINES = re.compile(
    r"algorithm|HS256|RS256|\bexp\b|expire|\brole\b|bcrypt|argon|passlib|pwdlib|hashlib|pbkdf|"
    r"compare_digest|jwt\.|\.decode\(|\.encode\(|verify_password|hash_password", re.I)
AUTH_FILES = re.compile(r"auth|security|user|token|jwt|login|register", re.I)
TRACE_LINES = re.compile(r"observability|attributes\s*=|set_attribute|start_as_current_span")


def section(title: str) -> None:
    print(f"\n== {title} ==")


def mask(line: str) -> str:
    return LONG_LITERAL.sub("<long literal hidden>", line.strip())[:160]


def scan(pattern, only_files=None, skip_dir=None) -> None:
    for path in sorted((BACKEND / "app").rglob("*.py")):
        if (only_files and not only_files.search(path.name)) or (skip_dir and skip_dir in path.parts):
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if pattern.search(line):
                print(f"  {path.relative_to(BACKEND)}:{number}: {mask(line)}")


def dependency_names(dependant):
    for dep in dependant.dependencies:
        yield getattr(dep.call, "__qualname__", repr(dep.call))
        yield from dependency_names(dep)


section("1. Routes with no authentication dependency (public)")
protected = 0
for route in app.routes:
    dependant = getattr(route, "dependant", None)
    if dependant is None:
        continue
    if any(AUTH_NAME.search(n) for n in dependency_names(dependant)):
        protected += 1
    else:
        print("  PUBLIC", sorted(route.methods or []), route.path)
print(f"  ({protected} routes have an authentication dependency)")

section("2. Sign-up and sign-in request fields")
spec = app.openapi()
schemas = spec.get("components", {}).get("schemas", {})
for path, item in spec["paths"].items():
    if re.search(r"register|signup|login|token|/users|/me", path):
        for method, op in item.items():
            for content_type, media in op.get("requestBody", {}).get("content", {}).items():
                schema = media.get("schema", {})
                name = schema.get("$ref", "").split("/")[-1]
                print(f"  {method.upper()} {path} [{content_type}]: {sorted(schemas.get(name, schema).get('properties', {}))}")

section("3. Auth-related settings (secret values are never printed)")
settings = get_settings()
for name in sorted(type(settings).model_fields):
    if re.search(r"secret|jwt|token|algorithm|expire|api_key", name, re.I):
        value = getattr(settings, name)
        if isinstance(value, str) and not re.search("algorithm", name, re.I):
            print(f"  {name}: {len(value)} characters")
        else:
            print(f"  {name}: {value}")

section("4. Installed auth packages")
for package in ("pyjwt", "python-jose", "authlib", "passlib", "bcrypt", "argon2-cffi", "pwdlib", "cryptography"):
    try:
        print(f"  {package} {metadata.version(package)}")
    except metadata.PackageNotFoundError:
        pass

section("5. Auth code lines")
scan(AUTH_LINES, only_files=AUTH_FILES)

section("6. Telemetry call sites outside observability/")
scan(TRACE_LINES, skip_dir="observability")