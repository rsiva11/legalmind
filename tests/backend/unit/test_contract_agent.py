import asyncio

import pytest

from factories import make_context
from app.agents.contract.agent import ContractAgent, _ground
from app.agents.contract.schemas import (
    ContractAnalysisInput,
    ContractFactsExtraction,
    ContractClausesExtraction,
    ContractObligationsExtraction,
    ContractExtraction,
    ExtractedFact,
    EvidenceRef,
)


def run(coro):
    return asyncio.run(coro)


def test_ground_removes_unsupported_findings():
    context = make_context()

    extraction = ContractExtraction(
        effective_date=ExtractedFact(
            value="1 March 2026",
            evidence=[
                EvidenceRef(
                    label="E1",
                    quote="effective 1 March 2026",
                )
            ],
        ),
        payment_terms=ExtractedFact(
            value="Unlimited payment period",
            evidence=[
                EvidenceRef(
                    label="E1",
                    quote="This text does not exist",
                )
            ],
        ),
    )

    grounded, dropped = _ground(extraction, context)

    assert grounded.effective_date is not None
    assert grounded.payment_terms is None
    assert dropped == 1


def test_ground_removes_unknown_evidence_labels():
    context = make_context()

    extraction = ContractExtraction(
        effective_date=ExtractedFact(
            value="1 March 2026",
            evidence=[
                EvidenceRef(
                    label="E99",
                    quote="effective 1 March 2026",
                )
            ],
        )
    )

    grounded, dropped = _ground(extraction, context)

    assert grounded.effective_date is None
    assert dropped == 1


def test_contract_agent_runs_three_extraction_stages(monkeypatch):
    agent = ContractAgent()

    context = make_context()

    facts = ContractFactsExtraction(
        effective_date=ExtractedFact(
            value="1 March 2026",
            evidence=[
                EvidenceRef(
                    label="E1",
                    quote="effective 1 March 2026",
                )
            ],
        )
    )

    clauses = ContractClausesExtraction()

    obligations = ContractObligationsExtraction()

    calls = []

    async def fake_ask_structured(messages, schema, **kwargs):
        calls.append((schema, kwargs))

        if schema is ContractFactsExtraction:
            return facts

        if schema is ContractClausesExtraction:
            return clauses

        if schema is ContractObligationsExtraction:
            return obligations

        raise AssertionError(f"Unexpected schema: {schema}")

    monkeypatch.setattr(
        agent,
        "ask_structured",
        fake_ask_structured,
    )

    data = ContractAnalysisInput(
        document_id="d",
        context=context,
    )

    result = run(agent.execute(data))

    assert len(calls) == 3

    assert [call[0] for call in calls] == [
        ContractFactsExtraction,
        ContractClausesExtraction,
        ContractObligationsExtraction,
    ]

    assert result.document_id == "d"
    assert result.effective_date is not None
    assert result.dropped_unverified == 0


def test_contract_agent_does_not_continue_after_stage_failure(monkeypatch):
    agent = ContractAgent()

    context = make_context()

    calls = []

    async def fake_ask_structured(messages, schema, **kwargs):
        calls.append(schema)

        if schema is ContractFactsExtraction:
            return ContractFactsExtraction()

        raise RuntimeError("simulated extraction failure")

    monkeypatch.setattr(
        agent,
        "ask_structured",
        fake_ask_structured,
    )

    data = ContractAnalysisInput(
        document_id="d",
        context=context,
    )

    with pytest.raises(RuntimeError):
        run(agent.execute(data))

    assert calls == [
        ContractFactsExtraction,
        ContractClausesExtraction,
    ]