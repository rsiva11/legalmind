"""Cross-platform, non-destructive operator commands for LegalMind Compose.

Python standard library only. Run from any working directory. Never prints
the rendered Compose configuration or automatically deletes containers/data.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
PROJECTS = {
    "external": "legalmind",
    "local": "legalmind-local",
    "monitoring": "legalmind-monitoring",
}
# Recognize the historical project without ever stopping it automatically.
FULL_STACKS = {"legalmind", "legalmind-local", "legalmind-demo"}


class OperatorError(Exception):
    """Safe operator-facing error, without subprocess output or credentials."""


def capture(args: list[str], *, failure: str, timeout: float = 30) -> str:
    """Read potentially sensitive CLI output privately; never print it."""
    try:
        result = subprocess.run(
            args, cwd=ROOT, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise OperatorError(failure) from None
    if result.returncode:
        raise OperatorError(failure)
    return result.stdout


def execute(args: list[str], *, failure: str) -> None:
    """Stream normal operational output; propagate failure without retrying."""
    try:
        result = subprocess.run(args, cwd=ROOT, check=False)
    except OSError:
        raise OperatorError(failure) from None
    if result.returncode:
        raise OperatorError(failure)


def compose_command(mode: str) -> list[str]:
    command = ["docker", "compose", "--project-directory", str(ROOT)]
    if mode == "local":
        command += ["--env-file", str(ROOT / ".env.mongodb-local")]
    command += ["-p", PROJECTS[mode]]
    if mode == "monitoring":
        command += ["-f", str(ROOT / "docker-compose.yml")]
    else:
        command += ["-f", str(ROOT / "compose.demo.yml")]
        if mode == "local":
            command += ["-f", str(ROOT / "compose.mongodb.local.yml")]
    return command


def check_docker() -> None:
    version = capture(
        ["docker", "compose", "version", "--short"],
        failure="Docker Compose v2 is required; install or start Docker Desktop/Engine.",
    )
    match = re.match(r"^v?(\d+)\.(\d+)", version.strip())
    if not match or tuple(map(int, match.groups())) < (2, 24):
        raise OperatorError("Docker Compose v2.24 or later is required.")
    os_type = capture(
        ["docker", "info", "--format", "{{.OSType}}"],
        failure="Cannot reach Docker Engine. Start Docker and check the active context.",
    ).strip()
    if os_type != "linux":
        raise OperatorError("LegalMind images require a Linux container engine.")


def require_config_files(mode: str) -> None:
    if mode != "monitoring" and not (ROOT / "backend" / ".env").is_file():
        raise OperatorError(
            "backend/.env is missing. Run the init-env command, then configure private credentials."
        )
    if mode == "local" and not (ROOT / ".env.mongodb-local").is_file():
        raise OperatorError(
            "Private .env.mongodb-local is missing. Follow deployment/MONGODB.md."
        )


def validate_config(mode: str, command: list[str]) -> None:
    """Validate the effective Compose model, not an independently parsed dotenv."""
    require_config_files(mode)
    rendered = capture(
        command + ["config", "--format", "json"],
        failure="Compose configuration is invalid or incomplete. Check private env files and YAML.",
        timeout=60,
    )
    try:
        config = json.loads(rendered)
        services = config["services"]
        required = {"jaeger", "prometheus"}
        if mode != "monitoring":
            required |= {"backend", "frontend"}
        if mode == "local":
            required.add("mongodb")
        if not required.issubset(services):
            raise ValueError
        if mode == "monitoring":
            return
        env = services["backend"]["environment"]
        # Never print the resolved environment or exception details.
        mongo = env.get("MONGODB_URI")
        groq = env.get("GROQ_API_KEY")
        jwt = env.get("JWT_SECRET_KEY")
        if not isinstance(mongo, str) or not mongo.strip().startswith(("mongodb://", "mongodb+srv://")):
            raise OperatorError("Configure a valid MONGODB_URI in the selected deployment.")
        if not isinstance(groq, str) or not groq.strip():
            raise OperatorError("Configure GROQ_API_KEY in backend/.env.")
        if not isinstance(jwt, str) or len(jwt.strip()) < 32:
            raise OperatorError("Configure a JWT signing secret of at least 32 characters.")
        if str(env.get("APP_ENV", "")).lower() != "testing":
            raise OperatorError("The local Compose launcher requires APP_ENV=testing.")
        if str(env.get("ENABLE_DEV_ENDPOINTS", "")).lower() != "false" or any(
            env.get(key) for key in ("DEV_USER_API_KEY", "DEV_REVIEWER_API_KEY")
        ):
            raise OperatorError("Development endpoints and keys must remain disabled.")
        if mode == "local":
            if env.get("MONGODB_DB_NAME") != "legalmind_local":
                raise OperatorError("The isolated local mode requires its own database.")
            local = services["mongodb"]["environment"]
            password = local.get("MONGODB_INITDB_ROOT_PASSWORD", "")
            if not isinstance(password, str) or not re.fullmatch(r"[A-Fa-f0-9]{64}", password):
                raise OperatorError("Use the generated 64-character hexadecimal local database password.")
    except (ValueError, KeyError, TypeError, AttributeError):
        raise OperatorError("Unable to validate the resolved Compose configuration safely.") from None


def check_conflicting_stacks(mode: str) -> None:
    if mode == "monitoring":
        return
    for project in sorted(FULL_STACKS - {PROJECTS[mode]}):
        running = capture(
            ["docker", "ps", "--filter", f"label=com.docker.compose.project={project}",
             "--format", "{{.ID}}"],
            failure="Unable to inspect running Docker projects.",
        )
        if running.strip():
            raise OperatorError(
                f"Conflicting Compose project '{project}' is running. "
                "Finish its jobs and stop it explicitly before switching."
            )


def init_env() -> None:
    """Create the blank private template once; never overwrite existing settings."""
    source = ROOT / "backend" / ".env.example"
    destination = ROOT / "backend" / ".env"
    try:
        template = source.read_bytes()
        fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(template)
    except FileExistsError:
        raise OperatorError("backend/.env already exists; it was not changed.") from None
    except OSError:
        raise OperatorError("Unable to create the private backend environment file.") from None
    print("Created backend/.env from the blank template. Configure your credentials privately.")


def is_link_or_reparse_point(path: Path) -> bool:
    """Reject symlinks and Windows junctions/reparse points, including dangling links."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def ensure_monitoring_token(
    mode: str, *, create: bool, repair_empty_placeholder: bool = False,
) -> None:
    """Maintain per-project scrape credentials without printing or rotating them.

    Compose file secrets are bind-mounted; non-root containers must be able
    to read the file. Protect its parent directory on the host.
    """
    directory = ROOT / ".legalmind-secrets"
    name = "metrics-host" if mode == "monitoring" else f"metrics-{mode}"
    path = directory / name
    try:
        if create:
            directory.mkdir(mode=0o700, exist_ok=True)
        if is_link_or_reparse_point(directory) or not directory.is_dir():
            raise OperatorError("Private scraper secret directory is missing or unsafe. Run init-monitoring.")
        if os.name != "nt" and stat.S_IMODE(directory.stat().st_mode) & 0o077:
            raise OperatorError("Set .legalmind-secrets directory permissions to 0700.")
        if is_link_or_reparse_point(path):
            raise OperatorError("Scraper credential path is a link or reparse point; operator review required.")
        if path.is_dir():
            if not (create and repair_empty_placeholder):
                raise OperatorError(
                    f"Expected scraper file .legalmind-secrets/{name}, but found a directory. "
                    "Stop the selected services, then run init-monitoring --repair-empty-placeholder."
                )
            # Docker can create a directory when a file bind source is absent.
            # Only remove the exact empty directory, with explicit operator consent.
            # rmdir never removes contents; nonempty directories remain untouched.
            try:
                path.rmdir()
            except OSError:
                raise OperatorError(
                    "Scraper placeholder is nonempty or in use; no contents were removed. "
                    "Inspect the directory privately and stop the affected services."
                ) from None
            print("Removed an empty scraper-file placeholder directory.")
        if create and not path.exists():
            # Create exclusively and start with restrictive permissions.
            # Only relax the file permissions after writing inside the
            # owner-private directory, for the two non-root containers.
            try:
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "w", encoding="ascii", newline="") as stream:
                    stream.write(secrets.token_hex(32))
                if os.name != "nt":
                    path.chmod(0o444)
            except FileExistsError:
                pass
        if is_link_or_reparse_point(path) or not path.is_file():
            raise OperatorError("Scraper secret is missing or unsafe. Run init-monitoring.")
        with path.open("r", encoding="ascii") as stream:
            token = stream.read(129)
        if not re.fullmatch(r"[a-f0-9]{64}", token):
            raise OperatorError("Scraper secret is invalid; use the documented rotation procedure.")
        if os.name != "nt" and stat.S_IMODE(path.stat().st_mode) & 0o444 != 0o444:
            raise OperatorError("Scraper file must be readable by non-root containers inside the private directory.")
    except (OSError, UnicodeError):
        raise OperatorError("Unable to provision/read the private scraper secret.") from None


def health(command: list[str], *, indexes: bool = False) -> None:
    # Check the selected project's frontend, not an unrelated service on host port 8080.
    capture(
        command + ["exec", "-T", "frontend", "wget", "-q", "-O", "/dev/null",
                   "http://127.0.0.1:8080/health"],
        failure="Frontend-to-backend health check failed. Inspect the selected project's status.",
        timeout=20,
    )
    if indexes:
        capture(
            command + ["exec", "-T", "backend", "python", "-m", "app.database.initialize", "--check"],
            failure="Vector index readiness check failed. Inspect backend diagnostics privately.",
            timeout=660,
        )
        print("PASS: both required vector indexes report compatible, queryable readiness.")
        capture(
            command + ["exec", "-T", "backend", "python", "-m", "app.observability.check_metrics"],
            failure="Authenticated Prometheus scrape check failed. Inspect monitoring privately.",
            timeout=75,
        )
        print("PASS: authenticated scrape, denied anonymous scrape and private gateway checks.")
    print("PASS: selected frontend can reach the healthy backend.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("init-env", "init-monitoring", "check", "up", "stop", "status", "logs", "verify"))
    parser.add_argument("--mode", choices=tuple(PROJECTS), default="external")
    parser.add_argument("--wait-timeout", type=int, default=600, help="Compose startup health wait (seconds)")
    parser.add_argument("--no-build", action="store_true", help="Reuse existing images on up")
    parser.add_argument("--repair-empty-placeholder", action="store_true",
                        help="With init-monitoring only: replace an empty directory at the scraper file path; never overwrite an existing token")
    parser.add_argument("--tail", type=int, default=80, help="Log lines per service")
    parser.add_argument("--follow", action="store_true", help="Follow logs until interrupted")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not 1 <= args.wait_timeout <= 3600:
        parser.error("--wait-timeout must be between 1 and 3600")
    if not 1 <= args.tail <= 1000:
        parser.error("--tail must be between 1 and 1000")
    if args.repair_empty_placeholder and args.action != "init-monitoring":
        parser.error("--repair-empty-placeholder is only valid with init-monitoring")
    if args.no_build and args.action != "up":
        parser.error("--no-build is only valid with up")
    if args.follow and args.action != "logs":
        parser.error("--follow is only valid with logs")
    if args.mode == "monitoring" and args.action == "verify":
        parser.error("verify requires the external or local application stack")
    try:
        if args.action == "init-env":
            init_env()
            return 0
        if args.action == "init-monitoring":
            ensure_monitoring_token(
                args.mode, create=True, repair_empty_placeholder=args.repair_empty_placeholder,
            )
            print("Private scraper credential is ready; no existing token was replaced.")
            return 0
        check_docker()
        command = compose_command(args.mode)
        require_config_files(args.mode)
        if args.action in ("check", "up"):
            ensure_monitoring_token(args.mode, create=args.action == "up")
            validate_config(args.mode, command)
            check_conflicting_stacks(args.mode)
            print(f"Configuration validated for {PROJECTS[args.mode]}.")
        if args.action == "check":
            return 0
        if args.action == "up":
            print("Use a dedicated test database. Finish jobs and stop any other backend using it.")
            if args.mode == "monitoring":
                execute(command + ["up", "-d", "--wait", "--wait-timeout", str(args.wait_timeout)],
                        failure="Monitoring startup failed; inspect status.")
                print("Monitoring containers started. Verify the host backend and telemetry separately.")
            else:
                execute(command + ["up", "-d", "--no-build" if args.no_build else "--build",
                                   "--wait", "--wait-timeout", str(args.wait_timeout)],
                        failure="Startup failed; inspect status and logs. No data was deleted.")
                health(command)
                print("LegalMind UI: http://127.0.0.1:8080")
                print("Jaeger UI: http://127.0.0.1:16688")
        elif args.action == "stop":
            print("Stopping containers only. Existing uploads, database and named volumes are preserved.")
            execute(command + ["stop"], failure="Stop failed; inspect status.")
        elif args.action == "status":
            execute(command + ["ps", "-a"], failure="Status command failed.")
        elif args.action == "logs":
            print("Logs may contain private operational information. Do not share them unredacted.")
            execute(command + ["logs", "--tail", str(args.tail)] + (["--follow"] if args.follow else []),
                    failure="Log command failed.")
        elif args.action == "verify":
            health(command, indexes=True)
        return 0
    except OperatorError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted. Check the project status; no automatic cleanup was attempted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
