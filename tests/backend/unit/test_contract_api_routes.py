"""Contract HTTP API compatibility, authentication and ownership regression tests."""
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.router import build_api_router
from app.config import get_settings
from app.core.middleware import register_security_middleware
from app.core.security import create_access_token
from app.orchestration.orchestrator import Orchestrator, Submission
from app.services.document_service import DocumentService

DOC = "a" * 32
JOB = "b" * 32
PREFIX = "/api/v1"
ROUTES = [
    ("post", "/contracts/upload", "202"),
    ("get", "/contracts", "200"),
    ("get", "/contracts/{contract_id}", "200"),
    ("delete", "/contracts/{contract_id}", "204"),
    ("post", "/contracts/{contract_id}/analysis", "202"),
    ("post", "/documents/upload", "202"),
    ("get", "/documents", "200"),
    ("get", "/documents/{document_id}", "200"),
    ("delete", "/documents/{document_id}", "204"),
    ("post", "/analysis/jobs", "202"),
    ("get", "/analysis/jobs/{job_id}", "200"),
    ("get", "/compliance/{job_id}", "200"),
    ("get", "/risks/{job_id}", "200"),
    ("get", "/reports/{job_id}", "200"),
    ("get", "/reports/{job_id}/markdown", "200"),
    ("get", "/reports/{job_id}/pdf", "200"),
]


@pytest.fixture
def api(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "enable_dev_endpoints", False)
    monkeypatch.setattr(settings, "jwt_secret_key", "synthetic-api-contract-test-secret-123456")
    monkeypatch.setattr(settings, "jwt_algorithm", "HS256")
    app = FastAPI()
    register_security_middleware(app)
    app.include_router(build_api_router())
    now = datetime.now(timezone.utc)
    record = dict(document_id=DOC, owner_id="alice", original_filename="synthetic.pdf",
                  extension=".pdf", size_bytes=10, sha256="c" * 64, status="ready",
                  created_at=now, updated_at=now)
    store = SimpleNamespace(get=AsyncMock(return_value=record),
                            list_documents=AsyncMock(return_value=[record]),
                            delete=AsyncMock())
    vectors = SimpleNamespace(delete_document=AsyncMock())
    app.state.documents = DocumentService(store, None, vectors)
    job = SimpleNamespace(initiator_id="alice", result=SimpleNamespace(initiator_id="alice"),
                          workflow="full_analysis", document_id=DOC)
    tasks = SimpleNamespace(get=AsyncMock(return_value=job), submit=AsyncMock())
    app.state.orchestrator = Orchestrator(tasks, guardrails=object(), document_store=store)

    async def profile(uid):
        return SimpleNamespace(user_id=uid, role="admin" if uid == "bob-admin" else "user",
                               is_active=True, session_version=0)

    app.state.auth = SimpleNamespace(get_profile=profile)
    return app, store, vectors, tasks


def auth(uid="alice", role="user"):
    return {"Authorization": "Bearer " + create_access_token(uid, role)}


def test_canonical_routes_and_schema(api):
    app, *_ = api
    schema = app.openapi()
    paths = schema["paths"]
    for method, path, code in ROUTES:
        operation = paths[PREFIX + path][method]
        assert code in operation["responses"]
        assert operation["security"]
    ids = [operation["operationId"] for item in paths.values()
           for method, operation in item.items()
           if method in {"get", "post", "put", "patch", "delete"}]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("method,path,_code", ROUTES)
def test_contract_routes_require_authentication(api, method, path, _code):
    app, *_ = api
    url = PREFIX + path.format(document_id=DOC, contract_id=DOC, job_id=JOB)
    kwargs = {}
    if path in ("/documents/upload", "/contracts/upload"):
        kwargs["files"] = {"file": ("synthetic.txt", b"synthetic", "text/plain")}
    elif path == "/contracts/{contract_id}/analysis":
        kwargs["json"] = {"jurisdiction": "IN", "contract_type": "service_agreement"}
    elif path == "/analysis/jobs":
        kwargs["json"] = {"document_id": DOC, "mode": "full_analysis",
                          "jurisdiction": "IN", "contract_type": "service_agreement"}
    with TestClient(app) as client:
        response = client.request(method.upper(), url, **kwargs)
        assert response.status_code == 401
        assert response.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize("uid,role", [("bob", "user"), ("bob-admin", "admin")])
def test_cross_account_contract_access_is_rejected(api, uid, role):
    app, store, vectors, tasks = api
    headers = auth(uid, role)
    with TestClient(app) as client:
        assert client.get(PREFIX + "/contracts", headers=headers).json() == []
        assert client.get(PREFIX + "/contracts/" + DOC, headers=headers).status_code == 404
        assert client.delete(PREFIX + "/contracts/" + DOC, headers=headers).status_code == 404
        assert client.post(PREFIX + "/contracts/" + DOC + "/analysis", headers=headers, json={
            "jurisdiction": "IN", "contract_type": "service_agreement",
        }).status_code == 404
        assert client.get(PREFIX + "/documents", headers=headers).json() == []
        assert client.get(PREFIX + "/documents/" + DOC, headers=headers).status_code == 404
        assert client.delete(PREFIX + "/documents/" + DOC, headers=headers).status_code == 404
        assert client.post(PREFIX + "/analysis/jobs", headers=headers, json={
            "document_id": DOC, "mode": "full_analysis",
            "jurisdiction": "IN", "contract_type": "service_agreement",
        }).status_code == 404
        for path in ("/analysis/jobs/", "/compliance/", "/risks/", "/reports/"):
            assert client.get(PREFIX + path + JOB, headers=headers).status_code == 404
        for fmt in ("pdf", "markdown"):
            assert client.get(PREFIX + "/reports/" + JOB + "/" + fmt,
                              headers=headers).status_code == 404
    store.delete.assert_not_awaited()
    vectors.delete_document.assert_not_awaited()
    tasks.submit.assert_not_awaited()


def test_document_owner_and_request_validation(api):
    app, store, *_ = api
    with TestClient(app) as client:
        headers = auth()
        response = client.get(PREFIX + "/documents?limit=200", headers=headers)
        assert response.status_code == 200
        assert response.json()[0]["document_id"] == DOC
        assert "owner_id" not in response.json()[0]
        assert response.headers["Cache-Control"] == "no-store"
        store.list_documents.assert_awaited_with("alice", 200)
        assert client.get(PREFIX + "/documents/" + DOC, headers=headers).status_code == 200
        assert client.get(PREFIX + "/documents?limit=201", headers=headers).status_code == 422
        assert client.get(PREFIX + "/documents/invalid", headers=headers).status_code == 422
        assert client.get(PREFIX + "/analysis/jobs/invalid", headers=headers).status_code == 422
        assert client.get(PREFIX + "/contracts", headers=headers).json() == [response.json()[0]]
        assert client.get(PREFIX + "/contracts/" + DOC, headers=headers).json() == response.json()[0]
        assert client.get(PREFIX + "/contracts/invalid", headers=headers).status_code == 422

def test_contract_analysis_uses_shared_admission_and_deduplication(api, monkeypatch):
    app, *_ = api
    submit = AsyncMock(return_value=Submission(
        job_id=JOB, workflow="full_analysis", reason="synthetic test",
    ))
    monkeypatch.setattr(app.state.orchestrator, "submit", submit)
    body = {"jurisdiction": "IN", "contract_type": "service_agreement"}
    with TestClient(app) as client:
        url = PREFIX + "/contracts/" + DOC + "/analysis"
        result = client.post(url, headers=auth(), json=body)
        assert result.status_code == 202
        assert result.json()["job_id"] == JOB
        first = submit.await_args
        assert first.args[0].document_id == DOC
        assert first.args[0].mode == "full_analysis"
        assert first.kwargs["initiator_id"] == "alice"
        assert len(first.kwargs["active_dedupe_key"]) == 64
        legacy = client.post(PREFIX + "/analysis/jobs", headers=auth(), json={
            **body, "document_id": DOC, "mode": "full_analysis",
        })
        assert legacy.status_code == 202
        assert submit.await_args.kwargs["active_dedupe_key"] == first.kwargs["active_dedupe_key"]
        assert client.post(url, headers=auth(), json={**body, "document_id": "c" * 32}).status_code == 422
        assert client.post(url, headers=auth(), json={**body, "mode": "legal_question"}).status_code == 422
        assert client.post(url, headers=auth(), json={"jurisdiction": "IN"}).status_code == 422
        assert submit.await_count == 2
