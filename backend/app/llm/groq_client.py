
"""Groq inference client with rate and request-budget controls."""

import logging
import time
from functools import lru_cache

from groq import AsyncGroq, GroqError
from pydantic import BaseModel

from app.config import get_settings
from app.llm.rate_limiter import TokenRateLimiter
from app.llm.token_manager import (
    ensure_budget,
    estimate_tokens,
    record_usage,
    reserve_budget,
)
from app.observability.metrics import record_llm_usage
from app.observability.tracing import trace_llm_call

logger = logging.getLogger(__name__)


class LLMResult(BaseModel):
    text: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    finish_reason: str | None = None
    waited_ms: int = 0


@lru_cache
def _get_client() -> AsyncGroq:
    settings = get_settings()

    if not settings.groq_api_key:
        raise RuntimeError(
            "GROQ_API_KEY is not set. Check backend/.env"
        )

    return AsyncGroq(
        api_key=settings.groq_api_key,
        timeout=settings.groq_timeout_seconds,
        max_retries=settings.groq_max_retries,
    )


@lru_cache
def get_limiter() -> TokenRateLimiter:
    settings = get_settings()

    return TokenRateLimiter(
        int(
            settings.groq_tpm_limit
            * settings.groq_tpm_safety
        )
    )


async def chat(
    messages: list[dict[str, str]],
    *,
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> LLMResult:
    settings = get_settings()
    model_name = model or settings.groq_model

    ensure_budget()

    cap = (
        settings.llm_max_tokens
        if max_tokens is None
        else max_tokens
    )

    if isinstance(cap, bool) or not isinstance(cap, int) or cap <= 0:
        raise ValueError("max_tokens must be a positive integer")

    estimated_prompt = sum(
        estimate_tokens(message["content"]) + 4
        for message in messages
    )

    reserved = estimated_prompt + cap

    with reserve_budget(reserved):
        return await _execute_chat(
            messages=messages,
            model_name=model_name,
            temperature=temperature,
            cap=cap,
            reserved=reserved,
        )


async def _execute_chat(
    *,
    messages: list[dict[str, str]],
    model_name: str,
    temperature: float | None,
    cap: int,
    reserved: int,
) -> LLMResult:
    settings = get_settings()
    limiter = get_limiter()

    waited_from = time.perf_counter()
    ticket = await limiter.acquire(reserved)

    waited_ms = int(
        (time.perf_counter() - waited_from) * 1000
    )

    extra: dict = {}

    if settings.llm_reasoning_effort:
        extra["reasoning_effort"] = (
            settings.llm_reasoning_effort
        )

    start = time.perf_counter()

    async with trace_llm_call(model_name) as span:
        try:
            response = await _get_client().chat.completions.create(
                model=model_name,
                messages=messages,
                temperature=(
                    settings.llm_temperature
                    if temperature is None
                    else temperature
                ),
                max_tokens=cap,
                **extra,
            )

        except GroqError as exc:
            latency_ms = int(
                (time.perf_counter() - start) * 1000
            )

            record_llm_usage(
                model=model_name,
                prompt_tokens=0,
                completion_tokens=0,
                latency_ms=latency_ms,
                waited_ms=waited_ms,
                error_type=type(exc).__name__,
            )

            logger.error(
                "Groq call failed model=%s error_type=%s status_code=%s",
                model_name,
                type(exc).__name__,
                getattr(exc, "status_code", None),
            )

            raise

        latency_ms = int(
            (time.perf_counter() - start) * 1000
        )

        usage = response.usage

        result = LLMResult(
            text=response.choices[0].message.content or "",
            model=response.model,
            prompt_tokens=usage.prompt_tokens if usage else 0,
            completion_tokens=usage.completion_tokens if usage else 0,
            latency_ms=latency_ms,
            finish_reason=response.choices[0].finish_reason,
            waited_ms=waited_ms,
        )

        if usage is not None:
            limiter.reconcile(
                ticket,
                result.prompt_tokens + result.completion_tokens,
            )

        record_usage(
            result.prompt_tokens,
            result.completion_tokens,
            result.latency_ms,
        )

        span.set_attribute(
            "llm.prompt_tokens",
            result.prompt_tokens,
        )
        span.set_attribute(
            "llm.completion_tokens",
            result.completion_tokens,
        )
        span.set_attribute(
            "llm.latency_ms",
            result.latency_ms,
        )
        span.set_attribute(
            "llm.waited_ms",
            result.waited_ms,
        )
        span.set_attribute(
            "llm.reserved_tokens",
            reserved,
        )

        if result.finish_reason:
            span.set_attribute(
                "llm.finish_reason",
                result.finish_reason,
            )

    record_llm_usage(
        model=result.model,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        latency_ms=result.latency_ms,
        waited_ms=result.waited_ms,
    )

    logger.info(
        "LLM call model=%s prompt_tokens=%d "
        "completion_tokens=%d finish_reason=%s "
        "latency_ms=%d waited_ms=%d reserved_tokens=%d",
        result.model,
        result.prompt_tokens,
        result.completion_tokens,
        result.finish_reason,
        result.latency_ms,
        result.waited_ms,
        reserved,
    )

    return result
