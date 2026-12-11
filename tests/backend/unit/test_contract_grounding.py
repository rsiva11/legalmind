"""Regression tests for deterministic contract evidence grounding."""
import asyncio
from unittest.mock import AsyncMock

import pytest

from app.agents.contract.agent import ContractAgent, _ground
from app.agents.contract.schemas import (
    ContractAnalysisInput, ContractExtraction, EvidenceRef,
    ExtractedFact, Party, ExtractedClause, Obligation,
)
from app.schemas.document import BuiltContext, EvidenceItem

TEXT = 'Acme Ltd shall pay invoices within 30 days. Beta Ltd is the supplier.'


def context(*, document_id='d', duplicate=False):
    item = EvidenceItem(label='E1', document_id=document_id,
                        chunk_index=0, page_number=1, text=TEXT, score=0.9)
    return BuiltContext(text=f'<evidence>\n[E1] (page 1)\n{TEXT}\n</evidence>',
                        evidence=[item, item] if duplicate else [item],
                        truncated=False)


def ref(quote='Acme Ltd shall pay invoices within 30 days.', label='E1'):
    return EvidenceRef(label=label, quote=quote)


@pytest.mark.parametrize('value,accepted', [('30 days', True), ('90 days', False), ('thirty days', True)])
def test_numeric_fact_support(value, accepted):
    result, dropped = _ground(ContractExtraction(payment_terms=ExtractedFact(value=value, evidence=[ref()])), context())
    assert (result.payment_terms is not None) == accepted
    assert dropped == int(not accepted)


@pytest.mark.parametrize('name,accepted', [('Acme Ltd', True), ('Gamma Ltd', False)])
def test_party_name_support(name, accepted):
    result, dropped = _ground(ContractExtraction(parties=[Party(name=name, evidence=[ref()])]), context())
    assert len(result.parties) == int(accepted)
    assert dropped == int(not accepted)


@pytest.mark.parametrize('deadline,accepted', [('30 days', True), ('60 days', False)])
def test_obligation_deadline_support(deadline, accepted):
    item = Obligation(obligated_party='Acme Ltd', action='Pay invoices', deadline=deadline, evidence=[ref()])
    result, dropped = _ground(ContractExtraction(obligations=[item]), context())
    assert len(result.obligations) == int(accepted)
    assert dropped == int(not accepted)


@pytest.mark.parametrize('reference', [ref(label='E99'), ref(quote='Payment is optional.')])
def test_invalid_reference_rejected(reference):
    result, dropped = _ground(ContractExtraction(payment_terms=ExtractedFact(value='30 days', evidence=[reference])), context())
    assert result.payment_terms is None
    assert dropped == 1


def test_duplicate_references_removed():
    fact = ExtractedFact(value='30 days', evidence=[ref(), ref()])
    result, dropped = _ground(ContractExtraction(payment_terms=fact), context())
    assert result.payment_terms.evidence == [ref()]
    assert dropped == 0


def test_duplicate_findings_removed_without_counting_as_rejected():
    party = Party(name='Acme Ltd', evidence=[ref()])
    clause = ExtractedClause(clause_type='payment', summary='Invoices due within 30 days', evidence=[ref()])
    duty = Obligation(obligated_party='Acme Ltd', action='Pay invoices', deadline='30 days', evidence=[ref()])
    result, dropped = _ground(ContractExtraction(parties=[party, party], clauses=[clause, clause], obligations=[duty, duty]), context())
    assert result.parties == [party]
    assert result.clauses == [clause]
    assert result.obligations == [duty]
    assert dropped == 0


def test_distinct_same_type_clauses_preserved():
    first = ExtractedClause(clause_type='payment', summary='Acme must pay invoices', evidence=[ref()])
    second = ExtractedClause(clause_type='payment', summary='Payment due within 30 days', evidence=[ref()])
    result, dropped = _ground(ContractExtraction(clauses=[first, second]), context())
    assert result.clauses == [first, second]
    assert dropped == 0


def test_valid_reference_survives_invalid_reference():
    fact = ExtractedFact(value='30 days', evidence=[ref(label='E99'), ref()])
    result, dropped = _ground(ContractExtraction(payment_terms=fact), context())
    assert result.payment_terms.evidence == [ref()]
    assert dropped == 0


@pytest.mark.parametrize('ctx,message', [(context(document_id='other'), 'document mismatch'), (context(duplicate=True), 'Duplicate evidence label')])
def test_invalid_evidence_identity_rejected_before_llm(monkeypatch, ctx, message):
    agent = ContractAgent()
    mock = AsyncMock()
    monkeypatch.setattr(agent, 'ask_structured', mock)
    with pytest.raises(ValueError, match=message):
        asyncio.run(agent.execute(ContractAnalysisInput(document_id='d', context=ctx)))
    mock.assert_not_awaited()


def test_empty_context_requires_no_llm(monkeypatch):
    agent = ContractAgent()
    mock = AsyncMock()
    monkeypatch.setattr(agent, 'ask_structured', mock)
    result = asyncio.run(agent.execute(ContractAnalysisInput(document_id='d', context=BuiltContext(text='', evidence=[], truncated=False))))
    assert result.evidence_labels == []
    assert result.dropped_unverified == 0
    mock.assert_not_awaited()
