"""Check the Git index for private env files and high-confidence secrets.

Never prints matched content. Run after staging changes, or in CI.
This is a targeted safety net, not a comprehensive secret/history audit.
"""
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]

SENSITIVE_NAMES = {
    "MONGODB_URI", "GROQ_API_KEY", "JWT_SECRET_KEY",
    "DEV_USER_API_KEY", "DEV_REVIEWER_API_KEY",
    "PASSWORD", "ADMIN_PASSWORD", "API_KEY", "SECRET_KEY",
}
PATTERNS = (
    r"gsk_[[:alnum:]_-]{30,}",
    r"-----BEGIN ([A-Z0-9]+ )*PRIVATE KEY-----",
    r"mongodb(\+srv)?://[^[:space:]/:@]+:[^[:space:]/@]+@",
)


def git(*args):
    return subprocess.run(
        ["git", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        check=False, cwd=REPO_ROOT,
    )


def main():
    tracked = git("ls-files", "-z")
    if tracked.returncode:
        print("Secret check failed: cannot read Git index.", file=sys.stderr)
        return 2
    findings = set()
    for raw in tracked.stdout.split(b"\0"):
        if not raw:
            continue
        path = raw.decode("utf-8", errors="surrogateescape")
        name = PurePosixPath(path).name
        if ".legalmind-secrets" in PurePosixPath(path).parts:
            findings.add((path, "private scraper credential tracked"))
        elif name == ".env" or (name.startswith(".env.") and name != ".env.example"):
            findings.add((path, "private environment file tracked"))
        elif name == ".env.example":
            result = git("show", ":" + path)
            if result.returncode:
                print("Secret check failed: cannot read staged template.", file=sys.stderr)
                return 2
            for line in result.stdout.decode("utf-8", errors="replace").splitlines():
                match = re.match(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$", line)
                if match and match[1].upper() in SENSITIVE_NAMES:
                    value = match[2].strip()
                    if value not in ("", "''", '""'):
                        findings.add((path, "nonempty sensitive template field: " + match[1]))
    for pattern in PATTERNS:
        result = git("grep", "--cached", "-I", "-l", "-z", "-E", "-e", pattern, "--")
        if result.returncode not in (0, 1):
            print("Secret check failed: Git scan did not complete.", file=sys.stderr)
            return 2
        for raw in result.stdout.split(b"\0"):
            if raw:
                findings.add((raw.decode("utf-8", errors="surrogateescape"), "possible credential"))
    for path, reason in sorted(findings):
        print(f"FAIL: {path!r}: {reason}")
    print("Tracked secret check " + ("FAILED" if findings else "PASSED"))
    return int(bool(findings))


if __name__ == "__main__":
    raise SystemExit(main())
