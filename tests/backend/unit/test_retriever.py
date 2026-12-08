
import asyncio
from types import SimpleNamespace

import pytest

from app.knowledge import retriever


def make_hit(document_id, chunk_index, text, score):
    return {
        "document_id": document_id,
        "chunk_index": chunk_index,
        "page_number": 1,
        "text": text,
        "score": score,
        "metadata": {},
    }


def configure_settings(monkeypatch, min_score=0.0, top_k=5):
    settings = SimpleNamespace(
        retrieval_min_score=min_score,
        retrieval_top_k=top_k,
    )
    monkeypatch.setattr(retriever, "get_settings", lambda: settings)


def test_retrieve_filters_scores_below_threshold(monkeypatch):
    configure_settings(monkeypatch, min_score=0.5)
    monkeypatch.setattr(
        retriever,
        "embed_query",
        lambda question: [0.1],
    )

    async def fake_search(vector, document_id, limit):
        assert document_id == "doc-1"
        assert limit == 5
        return [
            make_hit("doc-1", 1, "Below threshold", 0.49),
            make_hit("doc-1", 2, "At threshold", 0.50),
            make_hit("doc-1", 3, "Above threshold", 0.75),
        ]

    monkeypatch.setattr(retriever.vector_store, "search", fake_search)

    result = asyncio.run(
        retriever.retrieve("test question", "doc-1")
    )

    assert [chunk.chunk_index for chunk in result.chunks] == [2, 3]
    assert result.found is True


def test_retrieve_many_uses_one_batch_and_preserves_query_order(monkeypatch):
    configure_settings(monkeypatch)
    batch_calls = []

    def fake_embed_queries(questions):
        batch_calls.append(list(questions))
        return [[1.0], [2.0], [3.0]]

    monkeypatch.setattr(
        retriever,
        "embed_queries",
        fake_embed_queries,
    )

    async def fake_search(vector, document_id, limit):
        # Deliberately finish in a different order from the input.
        await asyncio.sleep({1.0: 0.03, 2.0: 0.01, 3.0: 0.0}[vector[0]])
        index = int(vector[0])
        return [
            make_hit(
                document_id,
                index,
                f"Evidence for query {index}",
                0.8,
            )
        ]

    monkeypatch.setattr(retriever.vector_store, "search", fake_search)

    questions = ["question 1", "question 2", "question 3"]
    results = asyncio.run(
        retriever.retrieve_many(questions, "doc-1")
    )

    assert batch_calls == [questions]
    assert [result.question for result in results] == questions
    assert [
        result.chunks[0].text for result in results
    ] == [
        "Evidence for query 1",
        "Evidence for query 2",
        "Evidence for query 3",
    ]


def test_retrieve_many_zero_concurrency_does_not_deadlock(monkeypatch):
    configure_settings(monkeypatch)

    monkeypatch.setattr(
        retriever,
        "embed_queries",
        lambda questions: [[1.0], [2.0]],
    )

    active_searches = 0
    max_active_searches = 0

    async def fake_search(vector, document_id, limit):
        nonlocal active_searches, max_active_searches

        active_searches += 1
        max_active_searches = max(
            max_active_searches,
            active_searches,
        )

        try:
            await asyncio.sleep(0.01)
            index = int(vector[0])
            return [
                make_hit(
                    document_id,
                    index,
                    f"Evidence {index}",
                    0.8,
                )
            ]
        finally:
            active_searches -= 1

    monkeypatch.setattr(retriever.vector_store, "search", fake_search)

    results = asyncio.run(
        asyncio.wait_for(
            retriever.retrieve_many(
                ["question 1", "question 2"],
                "doc-1",
                concurrency=0,
            ),
            timeout=2,
        )
    )

    assert len(results) == 2
    assert max_active_searches == 1



@pytest.mark.parametrize("top_k", [0, -1])
def test_retrieve_rejects_non_positive_top_k(monkeypatch, top_k):
    configure_settings(monkeypatch)

    monkeypatch.setattr(
        retriever,
        "embed_query",
        lambda question: [0.1],
    )

    async def fake_search(vector, document_id, limit):
        return []

    monkeypatch.setattr(
        retriever.vector_store,
        "search",
        fake_search,
    )

    with pytest.raises(ValueError):
        asyncio.run(
            retriever.retrieve(
                "test question",
                "doc-1",
                top_k=top_k,
            )
        )


@pytest.mark.parametrize("top_k", [0, -1])
def test_retrieve_many_rejects_non_positive_top_k(monkeypatch, top_k):
    configure_settings(monkeypatch)

    monkeypatch.setattr(
        retriever,
        "embed_queries",
        lambda questions: [[0.1] for _ in questions],
    )

    async def fake_search(vector, document_id, limit):
        return []

    monkeypatch.setattr(
        retriever.vector_store,
        "search",
        fake_search,
    )

    with pytest.raises(ValueError):
        asyncio.run(
            retriever.retrieve_many(
                ["test question"],
                "doc-1",
                top_k=top_k,
            )
        )
