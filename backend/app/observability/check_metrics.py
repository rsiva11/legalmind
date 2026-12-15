"""Verify protected internal metrics and actual Prometheus target health."""
import argparse
import json
import time
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from app.config import get_settings
from app.observability.scrape_auth import read_scrape_token


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(url: str, token: str | None = None, *, read: bool = False):
    headers = {"Authorization": "Bearer " + token} if token else {}
    try:
        with build_opener(NoRedirect()).open(Request(url, headers=headers), timeout=5) as response:
            return response.status, response.read(4 * 1024 * 1024) if read else b""
    except HTTPError as exc:
        code = exc.code
        exc.close()
        return code, b""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prometheus-url", default="http://prometheus:9090")
    parser.add_argument("--gateway-url", default="http://frontend:8080")
    parser.add_argument("--skip-gateway", action="store_true")
    args = parser.parse_args()
    try:
        token = read_scrape_token(get_settings().metrics_scrape_token_file)
        if fetch("http://127.0.0.1:8000/metrics")[0] != 401:
            raise RuntimeError("Anonymous scrape was not rejected")
        if fetch("http://127.0.0.1:8000/metrics", token)[0] != 200:
            raise RuntimeError("Authenticated scrape failed")
        if fetch("http://127.0.0.1:8000/health/details")[0] != 401:
            raise RuntimeError("Anonymous detailed health was not rejected")
        if not args.skip_gateway:
            for path in ("/metrics", "/health/details", "/openapi.json", "/api/v1/dev"):
                if fetch(args.gateway_url.rstrip("/") + path)[0] != 404:
                    raise RuntimeError("Diagnostic gateway restriction failed")
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            try:
                code, body = fetch(args.prometheus_url.rstrip("/") + "/api/v1/targets?state=active", read=True)
                if code == 200:
                    data = json.loads(body)
                    targets = data.get("data", {}).get("activeTargets", [])
                    if data.get("status") == "success" and any(
                        target.get("labels", {}).get("job") == "legalmind-backend"
                        and target.get("health") == "up"
                        for target in targets
                    ):
                        print("PASS: scrape authorization, diagnostic isolation and active Prometheus target")
                        return 0
            except (OSError, ValueError, AttributeError):
                pass
            time.sleep(2)
        raise RuntimeError("No healthy LegalMind scrape target")
    except Exception:
        # No provider response, target labels, URLs or credentials in output.
        print("FAIL: protected metrics or Prometheus target verification failed")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
