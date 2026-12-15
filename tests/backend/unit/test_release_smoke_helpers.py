"""Offline release-smoke regression checks; no live services or credentials."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest


ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location("release_smoke", ROOT / "scripts" / "release_smoke.py")
smoke = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(smoke)


@pytest.mark.parametrize("value", [None, "", "../invalid", "A" * 32, "a" * 31])
def test_checked_id_rejects_invalid_path_identifiers(value):
    with pytest.raises(smoke.Failure, match="Invalid document ID"):
        smoke.checked_id(value, "document ID")


def test_checked_id_accepts_hex():
    assert smoke.checked_id("a" * 32, "document ID") == "a" * 32


def test_gateway_diagnostics_require_404():
    with httpx.Client(base_url="http://localhost", transport=httpx.MockTransport(
        lambda request: httpx.Response(401)
    )) as client:
        with pytest.raises(smoke.Failure, match="expected"):
            smoke.check_diagnostics(client, True)
        smoke.check_diagnostics(client, False)


def test_gateway_diagnostics_all_blocked():
    visited = []
    def respond(request):
        visited.append(request.url.path)
        return httpx.Response(404)
    with httpx.Client(base_url="http://localhost", transport=httpx.MockTransport(respond)) as client:
        smoke.check_diagnostics(client, True)
    assert set(visited) == {"/metrics", "/health/details", "/docs", "/redoc",
                            "/openapi.json", "/api/v1/dev", "/api/v1/dev/flagged-job"}


def test_poll_has_bounded_request_timeout(monkeypatch):
    timeouts = []
    def check(client, method, path, **kwargs):
        timeouts.append(kwargs["timeout"])
        return SimpleNamespace(json=lambda: {"status": "ready"})
    monkeypatch.setattr(smoke, "check", check)
    assert smoke.poll(None, "/resource", {}, 3, {"processing"})["status"] == "ready"
    assert 0 < timeouts[0] <= 3


def test_invalid_polling_payload_fails(monkeypatch):
    monkeypatch.setattr(smoke, "check", lambda *args, **kwargs: SimpleNamespace(json=lambda: []))
    with pytest.raises(smoke.Failure, match="Unexpected polling response"):
        smoke.poll(None, "/resource", {}, 3, {"processing"})


def test_pending_review_checks_release_routes_without_approval(monkeypatch):
    visited = []
    monkeypatch.setattr(smoke, "poll", lambda *args: {"status": "pending_review", "workflow": "full_analysis"})
    def check(client, method, path, expected=200, **kwargs):
        visited.append((method, path, expected))
        return SimpleNamespace(json=lambda: {})
    monkeypatch.setattr(smoke, "check", check)
    job = "a" * 32
    with pytest.raises(smoke.Failure, match="does not resume"):
        smoke.resolve_job(None, job, {}, {}, 10, False)
    assert all(method == "GET" for method, _, _ in visited)
    assert len([item for item in visited if item[2] == 409]) == 5
