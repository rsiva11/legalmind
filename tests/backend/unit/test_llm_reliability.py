"""Deterministic Groq deadlines, retry admission and token accounting tests."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from groq import APIStatusError

from app.config import Settings
from app.llm import groq_client as client
from app.llm.rate_limiter import RateLimitWaitExceeded, TokenRateLimiter
from app.llm.token_manager import start_tracking

MESSAGES = [{"role": "user", "content": "Synthetic request"}]


def settings(**overrides):
    values = dict(groq_model="test-model", llm_max_tokens=10,
                  groq_max_retries=2, groq_admission_timeout_seconds=0.03,
                  groq_timeout_seconds=0.04, groq_call_timeout_seconds=0.3,
                  groq_retry_timeout_seconds=0.15, llm_reasoning_effort=None,
                  llm_temperature=0.1)
    values.update(overrides)
    return SimpleNamespace(**values)


def provider_error(status):
    response = httpx.Response(status, request=httpx.Request("POST", "https://example.test"))
    return APIStatusError("synthetic provider error", response=response, body=None)


def result():
    return client.LLMResult(text="ok", model="test-model", prompt_tokens=3,
                            completion_tokens=2, latency_ms=1)


def test_initial_admission_is_bounded(monkeypatch):
    s = settings()
    monkeypatch.setattr(client, "get_settings", lambda: s)
    execute = AsyncMock(side_effect=RateLimitWaitExceeded("admission"))
    monkeypatch.setattr(client, "_execute_chat", execute)
    with pytest.raises(RateLimitWaitExceeded):
        asyncio.run(client.chat(MESSAGES))
    assert execute.await_args.kwargs["max_wait_seconds"] == s.groq_admission_timeout_seconds
    execute.assert_awaited_once()


def test_total_call_deadline_cancels_attempt(monkeypatch):
    monkeypatch.setattr(client, "get_settings", lambda: settings(groq_call_timeout_seconds=0.02))
    cancelled = []

    async def blocked(**kwargs):
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.append(True)

    monkeypatch.setattr(client, "_execute_chat", blocked)
    with pytest.raises(client.LLMCallTimeout):
        asyncio.run(client.chat(MESSAGES))
    assert cancelled == [True]


@pytest.mark.parametrize("status", [429, 502, 503, 504])
def test_retryable_response_has_bounded_readmission(monkeypatch, status):
    s = settings()
    monkeypatch.setattr(client, "get_settings", lambda: s)
    monkeypatch.setattr(client, "get_limiter", lambda: TokenRateLimiter(100))
    monkeypatch.setattr(client, "_retry_delay", lambda *a: 0)
    execute = AsyncMock(side_effect=[provider_error(status), result()])
    monkeypatch.setattr(client, "_execute_chat", execute)
    assert asyncio.run(client.chat(MESSAGES)).text == "ok"
    assert execute.await_count == 2
    assert all(call.kwargs["max_wait_seconds"] <= s.groq_admission_timeout_seconds
               for call in execute.await_args_list)


@pytest.mark.parametrize("status", [400, 401, 403, 500])
def test_non_retryable_response_is_not_replayed(monkeypatch, status):
    monkeypatch.setattr(client, "get_settings", lambda: settings())
    execute = AsyncMock(side_effect=provider_error(status))
    monkeypatch.setattr(client, "_execute_chat", execute)
    with pytest.raises(APIStatusError):
        asyncio.run(client.chat(MESSAGES))
    execute.assert_awaited_once()


def test_provider_cooldown_exceeding_retry_budget_stops(monkeypatch):
    monkeypatch.setattr(client, "get_settings", lambda: settings())
    limiter = TokenRateLimiter(100)
    limiter.defer(10)
    monkeypatch.setattr(client, "get_limiter", lambda: limiter)
    execute = AsyncMock(side_effect=provider_error(429))
    monkeypatch.setattr(client, "_execute_chat", execute)
    with pytest.raises(APIStatusError):
        asyncio.run(client.chat(MESSAGES))
    execute.assert_awaited_once()


def test_retry_attempt_cap(monkeypatch):
    monkeypatch.setattr(client, "get_settings", lambda: settings())
    monkeypatch.setattr(client, "_retry_delay", lambda *a: 0)
    execute = AsyncMock(side_effect=provider_error(503))
    monkeypatch.setattr(client, "_execute_chat", execute)
    with pytest.raises(APIStatusError):
        asyncio.run(client.chat(MESSAGES))
    assert execute.await_count == 3


def test_provider_execution_timeout_preserves_unknown_usage(monkeypatch):
    s = settings(groq_timeout_seconds=0.02)
    monkeypatch.setattr(client, "get_settings", lambda: s)
    limiter = TokenRateLimiter(1000)
    monkeypatch.setattr(client, "get_limiter", lambda: limiter)

    async def blocked(**kwargs):
        await asyncio.Event().wait()

    create = AsyncMock(side_effect=blocked)
    monkeypatch.setattr(client, "_get_client", lambda: SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))))
    monkeypatch.setattr(client, "_record_metric", lambda **kwargs: None)

    async def run():
        tracker = start_tracking(1000)
        with pytest.raises(client.LLMProviderTimeout):
            await client.chat(MESSAGES)
        assert tracker.unknown_usage_calls == 1
        assert tracker.uncertain_tokens > 0
        assert tracker.reserved_tokens == 0
        assert limiter.used() == tracker.uncertain_tokens

    asyncio.run(run())
    create.assert_awaited_once()


def test_cancelled_admission_does_not_dispatch_or_charge(monkeypatch):
    s = settings(groq_admission_timeout_seconds=1)
    monkeypatch.setattr(client, "get_settings", lambda: s)
    limiter = TokenRateLimiter(100)
    monkeypatch.setattr(client, "get_limiter", lambda: limiter)
    create = AsyncMock()
    monkeypatch.setattr(client, "_get_client", lambda: SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))))

    async def run():
        tracker = start_tracking(1000)
        await limiter.acquire(100)
        pending = asyncio.create_task(client.chat(MESSAGES))
        await asyncio.sleep(0)
        pending.cancel()
        with pytest.raises(asyncio.CancelledError):
            await pending
        assert tracker.calls == 0
        assert tracker.reserved_tokens == 0
        assert limiter.used() == 100

    asyncio.run(run())
    create.assert_not_awaited()


@pytest.mark.parametrize("overrides", [
    {"groq_admission_timeout_seconds": -1},
    {"groq_call_timeout_seconds": 0},
    {"groq_retry_timeout_seconds": float("inf")},
    {"groq_max_retries": 6},
    {"groq_timeout_seconds": 0},
])
def test_invalid_deadlines_rejected(overrides):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **overrides)
