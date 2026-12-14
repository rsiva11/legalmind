"""Workflow routing, ownership, verified release and real PDF export."""
import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest
from fastapi import Response
from pypdf import PdfReader
from io import BytesIO

from app.agents.legal_assistant.schemas import LegalAnswer
from app.agents.summary.schemas import SummaryReport, SummaryLine
from app.agents.verification.schemas import VerificationReport, ItemVerification
from app.api.v1.review import escalate_review
from app.schemas.review_api import EscalateRequest
from app.core.security import Actor
from app.human_review.release import released_view
from app.orchestration.orchestrator import Orchestrator
from app.orchestration.router import route, RoutingError
from app.orchestration.state import WorkflowRequest, WorkflowState
from app.orchestration.task_manager import Job
from app.schemas.review import Review
from app.services.report_service import ReportService, ReportNotReadyError


@pytest.mark.parametrize('payload,expected', [({'question':'What is arbitration?'},'legal_question'), ({'document_id':'d1','mode':'full_analysis'},'full_analysis'), ({'document_id':'d1','mode':'document_qa','question':'What is the notice period?'},'document_qa')])
def test_workflow_routes(payload, expected):
    assert route(WorkflowRequest(**payload)).workflow == expected


@pytest.mark.parametrize('payload', [{}, {'mode':'full_analysis'}, {'document_id':'d1','mode':'document_qa'}])
def test_invalid_workflow_routes(payload):
    with pytest.raises(RoutingError):
        route(WorkflowRequest(**payload))


def make_job(*, full=False, flagged=False, verified=False):
    req = WorkflowRequest(document_id='d1',mode='full_analysis') if full else WorkflowRequest(question='What is arbitration?')
    state = WorkflowState.start(req, route(req), initiator_id='alice')
    state.needs_human_review = flagged
    if full:
        state.summary = SummaryReport(document_id='d1', status='ok', verification_result='pass',
            overview='Payment is due within thirty days of invoice.', overview_source='template',
            key_facts=[SummaryLine(text='Payment within thirty days', citations=['E1 p.1'])],
            compliance=[], risk=None, suggestions=[], could_not_confirm=[], disclaimer='Not legal advice.', markdown='')
        if verified:
            state.verification = VerificationReport(document_id='d1',result='pass',
                items=[ItemVerification(item_id='fact:payment_terms',kind='fact',label='Payment terms',verdict='verified')],
                withheld_item_ids=[], withheld_finding_ids=[],issues=[],semantic_checked=True,counts={'verified':1})
    else:
        state.legal_answer = LegalAnswer(answer='Arbitration is a dispute resolution process.', disclaimer='Not legal advice.', source='llm_general')
    state.complete()
    now = datetime.now(timezone.utc)
    return Job(job_id=state.request_id,workflow=state.workflow,document_id=state.document_id,initiator_id='alice',status='completed',created_at=now,started_at=now,finished_at=now,result=state)


def review(job, status):
    now = datetime.now(timezone.utc)
    return Review(review_id=job.job_id,job_id=job.job_id,workflow=job.workflow,document_id=job.document_id,status=status,created_at=now,decided_at=now,reviewer_id='reviewer')


def test_private_job_ownership():
    job = make_job()
    assert Orchestrator.can_access_job(job, Actor(actor_id='alice',role='user'))
    assert not Orchestrator.can_access_job(job, Actor(actor_id='bob',role='user'))
    assert not Orchestrator.can_access_job(job, Actor(actor_id='admin',role='admin'))


def test_legal_answer_release_and_review_hold():
    job = make_job(flagged=True)
    held = released_view(job,None)
    assert held.status == 'pending_review' and held.legal_answer is None
    approved = released_view(job,review(job,'approved'))
    assert approved.status == 'released' and approved.reviewed and approved.legal_answer.answer
    rejected = released_view(job,review(job,'rejected'))
    assert rejected.status == 'rejected' and rejected.legal_answer is None


def test_unverified_contract_is_not_silently_released():
    job = make_job(full=True)
    held = released_view(job,None)
    assert held.status == 'pending_review' and held.summary is None
    with pytest.raises(ReportNotReadyError) as exc:
        ReportService().ensure_released(held)
    assert exc.value.status == 409
    approved = released_view(job,review(job,'approved'))
    assert approved.status == 'released' and approved.summary.status == 'unverified'
    assert not approved.summary.key_facts


def test_verified_report_pdf_and_markdown():
    result = released_view(make_job(full=True,verified=True), None)
    assert result.status == 'released' and result.summary.key_facts
    service = ReportService()
    assert 'Payment' in service.to_markdown(result)
    pdf = service.to_pdf(result,document_name='synthetic.txt')
    assert pdf.startswith(b'%PDF-')
    reader = PdfReader(BytesIO(pdf))
    assert len(reader.pages) >= 1
    assert 'Payment' in ' '.join(page.extract_text() or '' for page in reader.pages)


def test_review_escalation_wires_the_injected_service():
    response, actor, service, controller = Response(), object(), object(), AsyncMock()
    body = EscalateRequest()
    result = asyncio.run(escalate_review(response=response, body=body, review_id='a'*32, actor=actor, escalations=service, controller=controller))
    controller.escalate.assert_awaited_once_with(response=response, review_id='a'*32, actor=actor, code=body.code, escalations=service)
    assert result is controller.escalate.return_value
