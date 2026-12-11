"""Regression tests for bounded, coverage-aware contract retrieval."""
import asyncio

import pytest

from app.config import get_settings
from app.knowledge.analysis_retrieval import (
    FACT_QUERIES, CLAUSE_QUERIES, build_analysis_context, retrieve_for_analysis,
)
from app.knowledge.context_builder import build_context
from app.schemas.document import RetrievalResult, RetrievedChunk


def chunk(index, score=0.8, text="evidence", document_id="d"):
    return RetrievedChunk(document_id=document_id, chunk_index=index,
                          page_number=index + 1, text=text, score=score)


def result(chunks):
    return RetrievalResult(question="test", found=bool(chunks), chunks=chunks)


def fake(table):
    async def retrieve(question, document_id, top_k=None):
        return result(table.get(question, []))
    return retrieve


def test_critical_facts_survive_similarity_pressure(monkeypatch):
    monkeypatch.setattr(get_settings(), "analysis_context_max_chars", 270)
    table = {
        FACT_QUERIES["parties"]: [chunk(0, .55, "a" * 100)],
        FACT_QUERIES["effective_date"]: [chunk(1, .56, "b" * 100)],
        CLAUSE_QUERIES["termination"]: [chunk(2, .99, "c" * 100), chunk(3, .98, "d" * 100)],
    }
    ctx = asyncio.run(build_analysis_context("d", retrieve_fn=fake(table)))
    assert [e.chunk_index for e in ctx.evidence] == [0, 1]
    assert ctx.truncated
    assert len(ctx.text) <= 270


def test_clause_representative_precedes_redundant_hit(monkeypatch):
    monkeypatch.setattr(get_settings(), "analysis_context_max_chars", 270)
    table = {
        CLAUSE_QUERIES["termination"]: [chunk(0, .99, "a" * 100), chunk(1, .98, "b" * 100)],
        CLAUSE_QUERIES["payment"]: [chunk(2, .70, "c" * 100)],
    }
    ctx = asyncio.run(build_analysis_context("d", retrieve_fn=fake(table)))
    assert [e.chunk_index for e in ctx.evidence] == [0, 2]


def test_duplicate_chunk_keeps_single_evidence_label():
    c = chunk(0)
    table = {FACT_QUERIES["parties"]: [c], FACT_QUERIES["effective_date"]: [c]}
    ctx = asyncio.run(build_analysis_context("d", retrieve_fn=fake(table)))
    assert [(e.label, e.chunk_index) for e in ctx.evidence] == [("E1", 0)]


def test_cross_document_evidence_rejected():
    table = {FACT_QUERIES["parties"]: [chunk(0, document_id="other")]}
    with pytest.raises(RuntimeError, match="document mismatch"):
        asyncio.run(retrieve_for_analysis("d", retrieve_fn=fake(table)))


def test_conflicting_chunk_identity_rejected():
    table = {FACT_QUERIES["parties"]: [chunk(0, text="a")],
             FACT_QUERIES["effective_date"]: [chunk(0, text="b")]}
    with pytest.raises(RuntimeError, match="Conflicting retrieved chunk identity"):
        asyncio.run(retrieve_for_analysis("d", retrieve_fn=fake(table)))


@pytest.mark.parametrize("k", [0, -1])
def test_invalid_top_k_rejected(k):
    with pytest.raises(ValueError, match="positive integer"):
        asyncio.run(retrieve_for_analysis("d", retrieve_fn=fake({}), top_k=k))


def test_exact_budget_and_one_character_short():
    r = result([chunk(0, text="Contract ₹ evidence")])
    expected = "<evidence>\n[E1] (page 1)\nContract ₹ evidence\n</evidence>"
    ctx = build_context(r, max_chars=len(expected))
    assert ctx.text == expected and not ctx.truncated
    short = build_context(r, max_chars=len(expected) - 1)
    assert short.text == "" and short.truncated


def test_oversized_chunk_skipped_without_label_gap():
    r = result([chunk(0, text="x" * 1000), chunk(1, text="short")])
    ctx = build_context(r, max_chars=100)
    assert ctx.truncated
    assert ctx.text == "<evidence>\n[E1] (page 2)\nshort\n</evidence>"
    assert ctx.evidence[0].chunk_index == 1


def test_empty_context_is_not_truncated():
    ctx = build_context(result([]), max_chars=0)
    assert ctx.text == "" and not ctx.evidence and not ctx.truncated


def test_separator_and_double_digit_labels_counted():
    r = result([chunk(i) for i in range(12)])
    full = build_context(r, max_chars=10000)
    exact = build_context(r, max_chars=len(full.text))
    assert exact == full
    short = build_context(r, max_chars=len(full.text) - 1)
    assert short.truncated and len(short.evidence) == 11
    assert len(short.text) < len(full.text)
