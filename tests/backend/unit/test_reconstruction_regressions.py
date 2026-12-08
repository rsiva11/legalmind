import asyncio

from app.knowledge import analysis_retrieval
from app.llm import token_manager
from app.schemas.document import RetrievalResult


def test_full_analysis_uses_batched_embeddings_path(monkeypatch):
    captured = {}

    async def fake_retrieve_many(questions, document_id, top_k=None, concurrency=4):
        captured["questions"] = list(questions)
        captured["document_id"] = document_id
        captured["top_k"] = top_k
        captured["concurrency"] = concurrency
        return [
            RetrievalResult(question=q, found=False, chunks=[])
            for q in questions
        ]

    monkeypatch.setattr(analysis_retrieval, "retrieve_many", fake_retrieve_many)
    result = asyncio.run(analysis_retrieval.retrieve_for_analysis("doc-1"))

    assert result.found is False
    assert len(captured["questions"]) == 21
    assert len(set(captured["questions"])) == 21
    assert captured["document_id"] == "doc-1"
    assert captured["concurrency"] == 4


def test_parallel_agent_usage_is_isolated_but_request_usage_is_shared():
    async def main():
        request_tracker = token_manager.start_tracking(budget=10000)

        async def agent(tokens, delay):
            tracker, token = token_manager.start_agent_tracking()
            try:
                await asyncio.sleep(delay)
                token_manager.record_usage(tokens, 0, 5)
                return tracker
            finally:
                token_manager.stop_agent_tracking(token)

        first, second = await asyncio.gather(
            agent(111, 0.02),
            agent(222, 0.0),
        )
        assert first.prompt_tokens == 111
        assert second.prompt_tokens == 222
        assert request_tracker.prompt_tokens == 333
        assert request_tracker.calls == 2

    asyncio.run(main())
