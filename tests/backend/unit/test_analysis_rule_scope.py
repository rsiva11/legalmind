"""Governed full-analysis admission regression tests (no external services)."""
import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from app.controllers.analysis_controller import AnalysisController
from app.core.security import Actor
from app.orchestration.state import WorkflowRequest
from app.services.analysis_service import AnalysisService


def test_missing_rule_scope_is_rejected_before_document_or_job_operations():
    orchestrator = AsyncMock()
    documents = AsyncMock()
    controller = AnalysisController(AnalysisService(orchestrator, documents))
    request = WorkflowRequest(document_id="d1", mode="full_analysis")
    with pytest.raises(HTTPException) as exc:
        asyncio.run(controller.create_job(
            body=request, actor=Actor(actor_id="alice", role="user")
        ))
    assert exc.value.status_code == 422
    assert "jurisdiction" in exc.value.detail.lower()
    documents.require_ready.assert_not_awaited()
    orchestrator.submit.assert_not_awaited()


def test_explicit_rule_scope_is_preserved_through_job_admission():
    orchestrator = AsyncMock()
    documents = AsyncMock()
    now = datetime.now(timezone.utc)
    documents.require_ready.return_value = SimpleNamespace(
        document_id="d1", owner_id="alice", status="ready",
        sha256="a" * 64, updated_at=now, processed_at=now,
        withheld_count=0, chunk_count=2, needs_review=False,
    )
    actor = Actor(actor_id="alice", role="user")
    request = WorkflowRequest(document_id="d1", mode="full_analysis",
                              jurisdiction="IN", contract_type="service_agreement")
    result = asyncio.run(AnalysisService(orchestrator, documents).submit(
        request=request, actor=actor
    ))
    documents.require_ready.assert_awaited_once_with("d1", actor)
    orchestrator.submit.assert_awaited_once()
    args, kwargs = orchestrator.submit.await_args
    assert args == (request,)
    assert args[0].jurisdiction == "IN"
    assert args[0].contract_type == "service_agreement"
    assert kwargs["initiator_id"] == "alice"
    assert kwargs["document_withheld_count"] == 0
    assert len(kwargs["active_dedupe_key"]) == 64
    assert result is orchestrator.submit.return_value


def test_general_legal_question_does_not_require_contract_scope():
    orchestrator = AsyncMock()
    documents = AsyncMock()
    request = WorkflowRequest(question="What is a notice period?")
    asyncio.run(AnalysisService(orchestrator, documents).submit(
        request=request, actor=Actor(actor_id="alice", role="user")
    ))
    documents.require_ready.assert_not_awaited()
    orchestrator.submit.assert_awaited_once_with(
        request, document_withheld_count=0, initiator_id="alice"
    )
