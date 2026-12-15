"""Verify protected internal metrics and actual Prometheus target health.

Print only fixed diagnostic labels and HTTP status codes, never credentials,
response bodies, target addresses, or raw provider errors.
"""
import argparse
import json
import sys
import time
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from app.config import get_settings
from app.observability.scrape_auth import read_scrape_token


class ProbeFailure(RuntimeError):
    """A deliberately safe operator-facing diagnostic."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(url: str, token: str | None = None, *, read: bool = False):
    headers = {"Authorization": "Bearer " + token} if token else {}
    # These are direct local/service-network requests. Do not send the
    # scraper credential or internal requests through an environment proxy.
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(
            Request(url, headers=headers), timeout=5
        ) as response:
            return response.status, response.read(4 * 1024 * 1024) if read else b""
    except HTTPError as exc:
        code = exc.code
        exc.close()
        return code, b""


def expect_status(label, url, expected, token=None):
    try:
        status, _ = fetch(url, token)
    except (OSError, ValueError):
        raise ProbeFailure(f"{label}: connection failed") from None
    if status != expected:
        hint = ""
        if label == "Anonymous metrics" and status == 503:
            hint = "; backend cannot read or validate its mounted scraper token"
        elif label == "Anonymous metrics" and status == 404:
            hint = "; raw metrics are disabled or the running backend lacks token configuration"
        elif label == "Authenticated metrics" and status == 401:
            hint = "; backend rejected the mounted scraper token"
        raise ProbeFailure(f"{label}: HTTP {status}, expected {expected}{hint}")
    print(f"PASS: {label} (HTTP {status})", flush=True)


def target_failure_reason(error):
    """Classify Prometheus lastError without echoing potentially private details."""
    value = error.lower() if isinstance(error, str) else ""
    if "401" in value or "unauthorized" in value:
        return "scraper authentication rejected (401); check matching secret mounts and recreate Prometheus"
    if "403" in value or "forbidden" in value:
        return "scraper access forbidden (403)"
    if "503" in value:
        return "backend scrape authorization unavailable (503); check backend secret readability"
    if "404" in value:
        return "scrape endpoint not found (404); check backend configuration"
    if "permission denied" in value or "no such file" in value:
        return "scraper credential file missing or unreadable in Prometheus"
    if "no such host" in value or "lookup" in value:
        return "Prometheus cannot resolve the backend service"
    if "connection refused" in value:
        return "Prometheus cannot connect to the backend service"
    if "timeout" in value or "deadline exceeded" in value:
        return "Prometheus scrape timed out"
    if "content-type" in value or "content type" in value or "parse" in value:
        return "Prometheus rejected the metric exposition format"
    return "target has not reported a successful scrape"


def check_target(prometheus_url, *, wait_seconds=40):
    deadline = time.monotonic() + wait_seconds
    reason = "Prometheus target status unavailable"
    while True:
        try:
            code, body = fetch(
                prometheus_url.rstrip("/") + "/api/v1/targets?state=active", read=True
            )
            if code != 200:
                reason = f"Prometheus targets API returned HTTP {code}"
            else:
                data = json.loads(body)
                targets = data.get("data", {}).get("activeTargets", [])
                if data.get("status") != "success" or not isinstance(targets, list):
                    reason = "Prometheus targets API returned an unexpected response"
                else:
                    matches = [
                        target for target in targets
                        if isinstance(target, dict)
                        and isinstance(target.get("labels"), dict)
                        and target["labels"].get("job") == "legalmind-backend"
                    ]
                    if not matches:
                        reason = "legalmind-backend scrape job missing; check loaded Prometheus configuration"
                    elif any(target.get("health") == "up" for target in matches):
                        print("PASS: Prometheus legalmind-backend target is UP", flush=True)
                        return
                    else:
                        reason = target_failure_reason(matches[0].get("lastError"))
        except OSError:
            reason = "Cannot reach the Prometheus targets API"
        except (ValueError, AttributeError, TypeError):
            reason = "Prometheus targets API returned an invalid response"
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ProbeFailure("Prometheus target: " + reason)
        time.sleep(min(2, remaining))


def verify(args):
    settings = get_settings()
    if not settings.otel_prometheus_enabled:
        raise ProbeFailure("Raw Prometheus metrics are disabled in backend configuration")
    if not settings.metrics_scrape_token_file:
        raise ProbeFailure("METRICS_SCRAPE_TOKEN_FILE is not configured in the backend")
    try:
        token = read_scrape_token(settings.metrics_scrape_token_file)
    except OSError:
        raise ProbeFailure("Backend scraper secret is missing or unreadable; check the read-only mount") from None
    except ValueError:
        raise ProbeFailure("Backend scraper secret has an invalid format; use the generated token") from None
    print("PASS: backend scraper secret is readable and valid", flush=True)
    local = "http://127.0.0.1:8000"
    expect_status("Anonymous metrics", local + "/metrics", 401)
    expect_status("Authenticated metrics", local + "/metrics", 200, token)
    expect_status("Anonymous detailed health", local + "/health/details", 401)
    if not args.skip_gateway:
        for path in ("/metrics", "/health/details", "/openapi.json", "/api/v1/dev"):
            expect_status("Gateway " + path, args.gateway_url.rstrip("/") + path, 404)
    check_target(args.prometheus_url)
    print("PASS: scrape authorization, diagnostic isolation and active Prometheus target")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prometheus-url", default="http://prometheus:9090")
    parser.add_argument("--gateway-url", default="http://frontend:8080")
    parser.add_argument("--skip-gateway", action="store_true")
    args = parser.parse_args()
    try:
        verify(args)
    except ProbeFailure as exc:
        print(f"FAIL: {exc}", file=sys.stderr, flush=True)
        return 1
    except Exception:
        # Never print an unexpected exception or response containing a secret.
        print("FAIL: unexpected monitoring probe error; inspect local diagnostics privately",
              file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
