import contextlib
import tempfile
import time
from dataclasses import dataclass

from fastapi import FastAPI
from fastapi.testclient import TestClient

from document_fixture import FakeDocumentStore, FakeVectors, fake_embed
from review_fixture import FakeReviewStore
from test_task_manager import FakeStore
from app.agents.legal_assistant.schemas import LegalAnswer
from app.api.router import build_api_router
from app.business_logic.escalation_rules import MESSAGES
from app.config import get_settings
from app.schemas.user import UserResponse
from app.services.auth_service import AuthError
from app.utils.time_utils import utc_now
from app.human_review.approval_service import ApprovalService
from app.human_review.review_service import ReviewService
from app.orchestration.orchestrator import Orchestrator
from app.orchestration.task_manager import TaskManager
from app.services.document_processor import DocumentProcessor
from app.services.document_service import DocumentService

USER_KEY = "user-key-0123456789abcdef"
REVIEWER_KEY = "reviewer-key-0123456789abcdef"
USER = {"X-API-Key": USER_KEY}
REVIEWER = {"X-API-Key": REVIEWER_KEY}
ANSWER = "Plain answer SENSITIVE-ANSWER."
SMALL_CONTRACT = b"1. Term. This Agreement lasts one year.\n"


async def legal_runner(state, deps=None):
    state.legal_answer = LegalAnswer(answer=ANSWER, disclaimer="d")
    state.complete()


async def flagged_legal_runner(state, deps=None):
    state.legal_answer = LegalAnswer(answer=ANSWER, disclaimer="d")
    state.needs_human_review = True
    state.review_codes = ["suspicious_document_content"]
    state.review_reasons = [MESSAGES["suspicious_document_content"]]
    state.complete()


class Recorder:
    """A workflow runner that records the states it is given."""

    def __init__(self):
        self.states = []

    async def __call__(self, state, deps=None):
        self.states.append(state)
        state.complete()


class FakeAuthService:
    """Explicit synthetic accounts for JWT identity validation."""

    def __init__(self):
        self.users = {
            actor_id: UserResponse(
                user_id=actor_id,
                email=f"{actor_id}@example.test",
                full_name=actor_id,
                role=role,
                is_active=True,
                created_at=utc_now(),
            )
            for actor_id, role in (
                ("alice", "user"),
                ("bob", "user"),
                ("reviewer-1", "admin"),
            )
        }

    async def get_profile(self, user_id):
        if user_id not in self.users:
            raise AuthError("not_found", status=404)
        return self.users[user_id]


@dataclass
class Api:
    client: TestClient
    jobs: FakeStore
    reviews: FakeReviewStore
    documents: FakeDocumentStore
    vectors: FakeVectors
    upload_dir: str


@contextlib.contextmanager
def make_api(monkeypatch, *, runner=legal_runner, dev=False, keys=True, ingest_fn=None):
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "dev_user_api_key", USER_KEY if keys else "")
    monkeypatch.setattr(settings, "dev_reviewer_api_key", REVIEWER_KEY if keys else "")
    with tempfile.TemporaryDirectory() as upload_dir:
        monkeypatch.setattr(settings, "upload_dir", upload_dir)
        app = FastAPI()
        app.state.auth = FakeAuthService()
        app.include_router(build_api_router(dev_endpoints=dev))
        jobs, review_store = FakeStore(), FakeReviewStore()
        doc_store, vectors = FakeDocumentStore(), FakeVectors()
        review_service = ReviewService(review_store)
        tasks = TaskManager(
            jobs, runner=runner, max_concurrent=2, timeout_seconds=5, on_finished=review_service.on_job_finished
        )
        processor = DocumentProcessor(
            doc_store, vectors, ingest_fn=ingest_fn, embed_fn=fake_embed, ready_timeout=1.0, poll_interval=0.01
        )
        app.state.job_store = jobs
        app.state.reviews = review_service
        app.state.approvals = ApprovalService(review_store)
        app.state.documents = DocumentService(doc_store, processor, vectors)
        app.state.orchestrator = Orchestrator(tasks, reviews=review_service)
        with TestClient(app) as client:  # one event loop for the whole test, so background work keeps running
            yield Api(client, jobs, review_store, doc_store, vectors, upload_dir)


def submit(api, body, headers=USER):
    return api.client.post("/api/v1/analysis/jobs", json=body, headers=headers)


def wait_result(api, job_id, headers=USER, tries=200):
    for _ in range(tries):
        r = api.client.get(f"/api/v1/analysis/jobs/{job_id}", headers=headers)
        if r.status_code != 200 or r.json()["status"] != "running":
            return r
        time.sleep(0.02)
    raise AssertionError("the job did not finish")


def upload(api, name="contract.txt", data=SMALL_CONTRACT, headers=USER):
    return api.client.post(
        "/api/v1/documents/upload", files={"file": (name, data, "application/octet-stream")}, headers=headers
    )


def wait_document(api, document_id, headers=USER, tries=300):
    for _ in range(tries):
        r = api.client.get(f"/api/v1/documents/{document_id}", headers=headers)
        if r.status_code != 200 or r.json()["status"] in ("ready", "failed"):
            return r
        time.sleep(0.02)
    raise AssertionError("the document did not finish processing")