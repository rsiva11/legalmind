"""Opt-in native contract extraction regression checks; no provider calls."""
import asyncio
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.agents.contract.schemas import (
    ContractFactsExtraction, ContractClausesExtraction, ContractObligationsExtraction,
)
from app.llm import groq_client, structured_output
from app.llm.native_contract_schema import contract_response_format

MODEL = "openai/gpt-oss-120b"
STAGES = (ContractFactsExtraction, ContractClausesExtraction, ContractObligationsExtraction)


def result(text):
    return groq_client.LLMResult(text=text, model=MODEL, prompt_tokens=100,
        completion_tokens=10, latency_ms=10, finish_reason="stop")


@pytest.mark.parametrize("schema", STAGES)
def test_strict_shape(schema):
    fmt = contract_response_format(schema, enabled=True, model=MODEL)
    assert fmt["json_schema"]["strict"] is True
    def visit(node):
        assert "$ref" not in node
        if node.get("type") == "object":
            assert node["additionalProperties"] is False
            assert set(node["required"]) == set(node["properties"])
            for child in node["properties"].values():
                visit(child)
        if node.get("type") == "array":
            visit(node["items"])
        for child in node.get("anyOf", []):
            visit(child)
    visit(fmt["json_schema"]["schema"])
    assert contract_response_format(schema, enabled=False, model=MODEL) is None


def test_native_keeps_local_validation(monkeypatch):
    monkeypatch.setattr(structured_output, "get_settings", lambda: SimpleNamespace(
        groq_native_contract_schema=True, groq_model=MODEL, llm_max_tokens=1024))
    # Invalid evidence label and empty evidence: still fail Pydantic validation.
    call = AsyncMock(return_value=result('{"clauses":[{"clause_type":"payment","summary":"Due","evidence":[]}]}'))
    monkeypatch.setattr(structured_output, "chat", call)
    with pytest.raises(structured_output.StructuredOutputError):
        asyncio.run(structured_output.chat_structured(
            [{"role":"user", "content":"Synthetic evidence"}], ContractClausesExtraction, max_attempts=1))
    assert call.call_args.kwargs["response_format"]["json_schema"]["strict"] is True
    assert call.call_count == 1


def test_default_preserves_legacy_call(monkeypatch):
    monkeypatch.setattr(structured_output, "get_settings", lambda: SimpleNamespace(
        groq_native_contract_schema=False, groq_model=MODEL, llm_max_tokens=1024))
    call = AsyncMock(return_value=result('{"clauses":[]}'))
    monkeypatch.setattr(structured_output, "chat", call)
    output = asyncio.run(structured_output.chat_structured(
        [{"role":"user", "content":"Synthetic evidence"}], ContractClausesExtraction))
    assert output.clauses == []
    assert "response_format" not in call.call_args.kwargs


def test_provider_format_is_reserved(monkeypatch):
    settings = SimpleNamespace(groq_model=MODEL, llm_max_tokens=100, groq_max_retries=0,
                               groq_call_timeout_seconds=120, groq_admission_timeout_seconds=65)
    monkeypatch.setattr(groq_client, "get_settings", lambda: settings)
    monkeypatch.setattr(groq_client, "ensure_budget", lambda: None)
    reservations = []
    def reserve(tokens):
        reservations.append(tokens)
        return nullcontext()
    monkeypatch.setattr(groq_client, "reserve_budget", reserve)
    call = AsyncMock(return_value=result('{"clauses":[]}'))
    monkeypatch.setattr(groq_client, "_execute_chat", call)
    messages = [{"role":"user", "content":"Synthetic evidence"}]
    fmt = contract_response_format(ContractClausesExtraction, enabled=True, model=MODEL)
    asyncio.run(groq_client.chat(messages, response_format=fmt))
    expected = sum(groq_client.estimate_tokens(m["content"])+4 for m in messages) + 100
    assert reservations == [expected + groq_client.response_format_token_reservation(fmt)]
    assert reservations[0] > expected
    assert call.call_args.kwargs["response_format"] == fmt
