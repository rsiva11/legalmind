"""Operator-only end-to-end trace export/retrieval check.

Run beside the active backend (inside its container or from backend on host).
No MongoDB credentials, JWTs, span payloads or provider keys are printed.
"""
from __future__ import annotations

import asyncio
import sys

import httpx

from app.config import get_settings
from app.observability.jaeger_client import (
    JaegerTraceClient,
    JaegerUnavailableError,
    TRACE_ID_PATTERN,
)

HEALTH_URL = "http://127.0.0.1:8000/health"


async def check() -> int:
    settings = get_settings()
    settings.validate_observability_configuration()
    if not settings.otel_enabled or not settings.otel_otlp_endpoint:
        print("FAIL: OTLP trace export is disabled or not configured.")
        return 1

    async with httpx.AsyncClient(timeout=5, trust_env=False, follow_redirects=False) as client:
        response = await client.get(HEALTH_URL)
        response.raise_for_status()
        trace_id = response.headers.get("X-Trace-Id", "")
    if not TRACE_ID_PATTERN.fullmatch(trace_id) or int(trace_id, 16) == 0:
        print("FAIL: backend health response has no valid trace ID.")
        return 1

    jaeger = JaegerTraceClient(
        settings.jaeger_query_url, settings.jaeger_query_timeout_seconds
    )
    try:
        async with asyncio.timeout(30):
            while True:
                try:
                    spans = await jaeger.get_trace(trace_id)
                except JaegerUnavailableError:
                    spans = []
                if any(span.get("service_name") == settings.app_name for span in spans):
                    print("PASS: fresh backend trace exported to and retrieved from Jaeger.")
                    return 0
                await asyncio.sleep(1)
    except TimeoutError:
        print("FAIL: fresh backend trace not retrievable from Jaeger within 30 seconds.")
        return 1


def main() -> int:
    try:
        return asyncio.run(check())
    except (httpx.HTTPError, RuntimeError, ValueError):
        print("FAIL: backend health request or observability configuration is invalid.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
