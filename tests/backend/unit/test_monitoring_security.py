"""HTTP-level monitoring authorization without MongoDB or provider calls."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1 import health
from app.config import get_settings
from app.core.middleware import register_security_middleware
from app.core.security import create_access_token
from app.main import create_app, register_metrics_endpoint


@pytest.fixture
def api(monkeypatch, tmp_path):
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "testing")
    monkeypatch.setattr(settings, "jwt_secret_key", "synthetic-monitoring-test-jwt-signing-secret")
    monkeypatch.setattr(settings, "otel_prometheus_enabled", True)
    token_file = tmp_path / "scraper"
    token = "a" * 64
    token_file.write_text(token, encoding="ascii")
    monkeypatch.setattr(settings, "metrics_scrape_token_file", str(token_file))
    app = FastAPI()
    register_security_middleware(app)
    app.include_router(health.router)
    register_metrics_endpoint(app)
    app.state.auth = SimpleNamespace(get_profile=AsyncMock(side_effect=lambda uid: SimpleNamespace(
        user_id=uid, role="admin" if uid == "admin" else "user",
        is_active=True, session_version=0,
    )))
    controller = SimpleNamespace(
        health=AsyncMock(),
        health_details=AsyncMock(),
    )
    from fastapi.responses import JSONResponse
    controller.health.return_value = JSONResponse({"status": "ok", "database": "up"})
    controller.health_details.return_value = JSONResponse({"status": "synthetic"})
    app.dependency_overrides[health.get_health_controller] = lambda: controller
    return app, settings, token_file, token, controller


@pytest.mark.parametrize("headers", [
    {}, {"Authorization": "Bearer invalid"}, {"X-API-Key": "a" * 64},
    {"X-Forwarded-For": "127.0.0.1"}, {"Authorization": "Basic " + "a" * 64},
    {"Authorization": "Bearer " + "b" * 64},
])
def test_anonymous_and_wrong_scraper_credentials_rejected(api, headers):
    app, *_ = api
    with TestClient(app) as client:
        result = client.get("/metrics", headers=headers)
        assert result.status_code == 401
        assert result.headers["Cache-Control"] == "no-store"


def test_valid_scraper_token_is_not_a_user_credential(api):
    app, _, _, token, controller = api
    with TestClient(app) as client:
        headers = {"Authorization": "Bearer " + token}
        assert client.get("/metrics", headers=headers).status_code == 200
        assert client.get("/health/details", headers=headers).status_code == 401
        controller.health_details.assert_not_awaited()


def test_admin_details_only_and_public_health(api):
    app, *_ = api
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/health/details").status_code == 401
        user = {"Authorization": "Bearer " + create_access_token("user", "user")}
        admin = {"Authorization": "Bearer " + create_access_token("admin", "admin")}
        assert client.get("/health/details", headers=user).status_code == 403
        assert client.get("/health/details", headers=admin).status_code == 200
        assert client.get("/metrics", headers=admin).status_code == 401


def test_missing_invalid_or_unconfigured_scraper_file_fails_closed(api, monkeypatch):
    app, settings, token_file, token, _ = api
    with TestClient(app) as client:
        headers = {"Authorization": "Bearer " + token}
        token_file.write_text("invalid", encoding="ascii")
        assert client.get("/metrics", headers=headers).status_code == 503
        token_file.unlink()
        assert client.get("/metrics", headers=headers).status_code == 503
        monkeypatch.setattr(settings, "metrics_scrape_token_file", "")
        assert client.get("/metrics", headers=headers).status_code == 404


@pytest.mark.parametrize("environment", ["testing", "production"])
def test_non_development_has_no_public_documentation_routes(api, monkeypatch, environment):
    _, settings, *_ = api
    monkeypatch.setattr(settings, "app_env", environment)
    app = create_app()
    assert app.docs_url is None
    assert app.redoc_url is None
    assert app.openapi_url is None
