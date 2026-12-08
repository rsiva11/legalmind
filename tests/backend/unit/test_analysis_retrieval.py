import asyncio
from typing import get_args

from app.config import get_settings

from app.agents.contract.schemas import ClauseType
from app.agents.verification.agent import FACT_FIELDS
from app.knowledge.analysis_retrieval import (
    CLAUSE_QUERIES, FACT_QUERIES, build_analysis_context, retrieve_for_analysis,
)
from app.schemas.document import RetrievalResult, RetrievedChunk



DISTINCT_QUERIES = set(FACT_QUERIES.values()) | set(CLAUSE_QUERIES.values())


def chunk(i, score, text="t"):
    return RetrievedChunk(document_id="d", chunk_index=i, page_number=i + 1, text=text, score=score)


def fake_retrieve(table, calls=None):
    async def fn(question, document_id, top_k=None):
        if calls is not None:
            calls.append((question, document_id, top_k))
        chunks = table.get(question, [])
        return RetrievalResult(question=question, found=bool(chunks), chunks=chunks)
    return fn


def test_clause_queries_match_clause_types():
    assert set(CLAUSE_QUERIES) == set(get_args(ClauseType))


def test_fact_queries_match_contract_facts():
    assert set(FACT_QUERIES) == {"parties", *FACT_FIELDS}


def test_one_search_per_distinct_query():
    calls = []
    asyncio.run(retrieve_for_analysis("d", retrieve_fn=fake_retrieve({}, calls), top_k=2))
    assert len(DISTINCT_QUERIES) == 21
    assert {c[0] for c in calls} == DISTINCT_QUERIES
    assert len(calls) == len(DISTINCT_QUERIES)  # no query is run twice
    assert {c[1:] for c in calls} == {("d", 2)}


def test_merge_dedupes_and_ranks_by_similarity_first():
    table = {
        FACT_QUERIES["termination_notice"]: [
            chunk(5, 0.45),
            chunk(2, 0.92),
        ],
        CLAUSE_QUERIES["termination"]: [
            chunk(5, 0.40),
        ],
        CLAUSE_QUERIES["payment"]: [
            chunk(5, 0.35),
            chunk(7, 0.80),
        ],
    }

    res = asyncio.run(
        retrieve_for_analysis("d", retrieve_fn=fake_retrieve(table))
    )

    assert res.found is True
    assert [c.chunk_index for c in res.chunks] == [2, 7, 5]
    assert res.chunks[2].score == 0.45



def test_nothing_found():
    res = asyncio.run(retrieve_for_analysis("d", retrieve_fn=fake_retrieve({})))
    assert (res.found, res.chunks) == (False, [])


def test_budget_drops_whole_chunks_and_flags_truncation(monkeypatch):
    monkeypatch.setattr(get_settings(), "analysis_context_max_chars", 12000)  # two 5000-char chunks fit, three do not
    big = "x" * 5000
    table = {
        FACT_QUERIES["parties"]: [chunk(1, 0.9, big)],
        FACT_QUERIES["effective_date"]: [chunk(2, 0.8, big)],
        FACT_QUERIES["governing_law"]: [chunk(3, 0.7, big)],
    }
    ctx = asyncio.run(build_analysis_context("d", retrieve_fn=fake_retrieve(table)))
    assert [e.label for e in ctx.evidence] == ["E1", "E2"]
    assert ctx.truncated is True

def test_zero_concurrency_does_not_deadlock():
    async def fake_retrieval(question, document_id, top_k=None):
        return RetrievalResult(
            question=question,
            found=False,
            chunks=[],
        )

    async def run_test():
        return await asyncio.wait_for(
            retrieve_for_analysis(
                "d",
                retrieve_fn=fake_retrieval,
                concurrency=0,
            ),
            timeout=1.0,
        )

    result = asyncio.run(run_test())

    assert result.found is False
    assert result.chunks == []


def test_merge_uses_match_frequency_then_chunk_index_for_ties():
    table = {
        FACT_QUERIES["termination_notice"]: [
            chunk(5, 0.80),
            chunk(2, 0.80),
        ],
        CLAUSE_QUERIES["termination"]: [
            chunk(5, 0.80),
            chunk(2, 0.80),
        ],
        CLAUSE_QUERIES["payment"]: [
            chunk(7, 0.80),
        ],
    }

    res = asyncio.run(
        retrieve_for_analysis("d", retrieve_fn=fake_retrieve(table))
    )

    assert [c.chunk_index for c in res.chunks] == [2, 5, 7]


def test_context_text_does_not_exceed_budget(monkeypatch):
    from app.knowledge.context_builder import build_context

    result = RetrievalResult(
        question="test",
        found=True,
        chunks=[chunk(1, 0.9, "Contract evidence")],
    )

    # The complete rendered context must fit the budget.
    ctx = build_context(result, max_chars=100)

    assert len(ctx.text) <= 100


def test_zero_budget_does_not_fall_back_to_default():
    from app.knowledge.context_builder import build_context

    result = RetrievalResult(
        question="test",
        found=True,
        chunks=[chunk(1, 0.9, "Contract evidence")],
    )

    ctx = build_context(result, max_chars=0)

    assert ctx.evidence == []
    assert ctx.truncated is True


def test_context_text_does_not_exceed_budget():
    from app.knowledge.context_builder import build_context

    result = RetrievalResult(
        question="test",
        found=True,
        chunks=[chunk(1, 0.9, "Contract evidence")],
    )

    block = "[E1] (page 2)\nContract evidence"
    budget = len(block) + 2

    ctx = build_context(result, max_chars=budget)

    assert len(ctx.text) <= budget
    assert ctx.truncated is True
