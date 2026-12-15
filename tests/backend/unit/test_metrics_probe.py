"""Monitoring probe diagnostics must be actionable without leaking secrets."""
from types import SimpleNamespace

import pytest

from app.observability import check_metrics as probe


@pytest.mark.parametrize("error,expected", [
    ("server returned HTTP status 401 Unauthorized: private payload", "authentication rejected"),
    ("permission denied: private filename", "missing or unreadable"),
    ("dial tcp: lookup internal-host: no such host", "cannot resolve"),
    ("context deadline exceeded", "timed out"),
    ("unknown private payload", "not reported a successful scrape"),
])
def test_target_errors_are_classified_without_raw_details(error, expected):
    reason = probe.target_failure_reason(error)
    assert expected in reason
    assert "private" not in reason
    assert "internal-host" not in reason


def test_missing_backend_secret_reports_failure(monkeypatch):
    monkeypatch.setattr(probe, "get_settings", lambda: SimpleNamespace(
        otel_prometheus_enabled=True, metrics_scrape_token_file="/private/path"))
    def missing(_):
        raise OSError("private filename")
    monkeypatch.setattr(probe, "read_scrape_token", missing)
    with pytest.raises(probe.ProbeFailure, match="missing or unreadable") as exc:
        probe.verify(SimpleNamespace())
    assert "private filename" not in str(exc.value)


def test_unexpected_gateway_status_identifies_boundary(monkeypatch):
    monkeypatch.setattr(probe, "fetch", lambda *args: (200, b"private"))
    with pytest.raises(probe.ProbeFailure, match="Gateway /metrics: HTTP 200, expected 404"):
        probe.expect_status("Gateway /metrics", "http://frontend:8080/metrics", 404)


def test_prometheus_auth_failure_is_reported_without_raw_error(monkeypatch):
    body = b'{"status":"success","data":{"activeTargets":[{"labels":{"job":"legalmind-backend"},"health":"down","lastError":"401 Unauthorized secret-value"}]}}'
    monkeypatch.setattr(probe, "fetch", lambda *a, **kw: (200, body))
    with pytest.raises(probe.ProbeFailure, match="authentication rejected") as exc:
        probe.check_target("http://prometheus:9090", wait_seconds=0)
    assert "secret-value" not in str(exc.value)


def test_up_target_passes(monkeypatch, capsys):
    body = b'{"status":"success","data":{"activeTargets":[{"labels":{"job":"legalmind-backend"},"health":"up"}]}}'
    monkeypatch.setattr(probe, "fetch", lambda *a, **kw: (200, body))
    probe.check_target("http://prometheus:9090", wait_seconds=0)
    assert "target is UP" in capsys.readouterr().out
