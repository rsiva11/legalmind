"""Offline regression tests for Jaeger endpoint configuration and query handling."""
import asyncio

import httpx
import pytest

from app.config import Settings
from app.observability.jaeger_client import JaegerTraceClient, JaegerUnavailableError


@pytest.mark.parametrize("query,otlp", [
    ("http://127.0.0.1:16687", "http://127.0.0.1:4318"),
    ("http://jaeger:16686", "http://jaeger:4318"),
    ("https://traces.example.test", None),
])
def test_supported_configuration(query, otlp):
    Settings(_env_file=None, jaeger_query_url=query,
             otel_otlp_endpoint=otlp).validate_observability_configuration()


@pytest.mark.parametrize("overrides", [
    {"jaeger_query_url": "jaeger:16686"},
    {"jaeger_query_url": "http://jaeger:16686/api/traces"},
    {"jaeger_query_url": "http://jaeger:99999"},
    {"otel_otlp_endpoint": "http://jaeger:4318/v1/traces"},
    {"jaeger_query_timeout_seconds": 0},
    {"jaeger_query_timeout_seconds": float("inf")},
])
def test_invalid_configuration(overrides):
    values = {"jaeger_query_url": "http://jaeger:16686",
              "otel_otlp_endpoint": "http://jaeger:4318",
              "jaeger_query_timeout_seconds": 5}
    values.update(overrides)
    with pytest.raises(RuntimeError):
        Settings(_env_file=None, **values).validate_observability_configuration()


@pytest.mark.parametrize("status,payload,unavailable", [
    (404, {}, False),
    (200, {"data": []}, False),
    (200, {"data": None}, True),
    (200, {}, True),
    (200, {"data": [{"traceID": "b" * 32}]}, True),
    (200, {"data": [{"traceID": "a" * 32, "spans": []}]}, True),
    (503, {}, True),
])
def test_trace_query_distinguishes_missing_and_unavailable(monkeypatch, status, payload, unavailable):
    original = httpx.AsyncClient

    def handler(request):
        assert str(request.url) == "http://jaeger:16686/api/traces/" + "a" * 32
        return httpx.Response(status, json=payload)

    def client(**kwargs):
        return original(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", client)
    jaeger = JaegerTraceClient("http://jaeger:16686")
    if unavailable:
        with pytest.raises(JaegerUnavailableError):
            asyncio.run(jaeger.get_trace("a" * 32))
    else:
        assert asyncio.run(jaeger.get_trace("a" * 32)) == []
