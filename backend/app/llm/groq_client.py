"""Groq inference with bounded retries and observable token accounting."""

from __future__ import annotations

import asyncio
import logging
import math
import time

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache

from groq import AsyncGroq, GroqError
from pydantic import BaseModel

from app.config import get_settings
from app.llm.rate_limiter import TokenRateLimiter
from app.llm.token_manager import (
    ensure_budget,
    estimate_tokens,
    record_unknown_usage,
    record_usage,
    reserve_budget,
)
from app.observability.metrics import record_llm_usage
from app.observability.tracing import trace_llm_call


logger = logging.getLogger(__name__)

MAX_RETRY_WAIT_SECONDS = 60.0

SAFE_FINISH_REASONS = frozenset({
    "stop",
    "length",
    "tool_calls",
    "function_call",
    "content_filter",
})


class LLMResult(BaseModel):
    text: str
    model: str

    prompt_tokens: int
    completion_tokens: int

    latency_ms: int

    finish_reason: str | None = None
    waited_ms: int = 0
    usage_known: bool = True


@lru_cache
def _get_client() -> AsyncGroq:

    settings = get_settings()

    if not settings.groq_api_key:
        raise RuntimeError(
            "GROQ_API_KEY is not configured"
        )

    return AsyncGroq(
        api_key=settings.groq_api_key,
        timeout=settings.groq_timeout_seconds,

        # Every retry must pass through LegalMind's
        # token budget and rate limiter.
        max_retries=0,
    )


@lru_cache
def get_limiter() -> TokenRateLimiter:

    settings = get_settings()

    limit = settings.groq_tpm_limit
    safety = settings.groq_tpm_safety

    if limit < 0:
        raise ValueError(
            "Groq TPM limit cannot be negative"
        )

    if limit == 0:
        return TokenRateLimiter(0)

    if (
        not math.isfinite(safety)
        or not 0 < safety <= 1
    ):
        raise ValueError(
            "Groq TPM safety factor must be in (0, 1]"
        )

    effective_limit = int(
        limit * safety
    )

    if effective_limit <= 0:
        raise ValueError(
            "Effective Groq token limit is invalid"
        )

    return TokenRateLimiter(
        effective_limit
    )


def _elapsed_ms(
    started: float,
) -> int:

    return max(
        0,
        int(
            (time.perf_counter() - started)
            * 1000
        ),
    )


def _status_code(
    exc: BaseException,
) -> int | None:

    if not isinstance(exc, GroqError):
        return None

    status = getattr(
        exc,
        "status_code",
        None,
    )

    return status if isinstance(status, int) else None


def _retry_delay(
    exc: BaseException,
    attempt: int,
) -> float:
    """Respect Retry-After when supplied by the provider."""

    fallback = min(
        30.0,
        float(2 ** min(attempt - 1, 5)),
    )

    response = getattr(
        exc,
        "response",
        None,
    )

    headers = getattr(
        response,
        "headers",
        None,
    )

    if headers is None:
        return fallback

    milliseconds = headers.get(
        "retry-after-ms"
    )

    if milliseconds:
        try:
            seconds = float(milliseconds) / 1000

            if math.isfinite(seconds) and seconds >= 0:
                return max(0.25, seconds)

        except (ValueError, TypeError):
            pass

    value = headers.get(
        "retry-after"
    )

    if not value:
        return fallback

    try:
        seconds = float(value)

        if math.isfinite(seconds) and seconds >= 0:
            return max(0.25, seconds)

    except (ValueError, TypeError):
        pass

    try:
        deadline = parsedate_to_datetime(value)

        if deadline.tzinfo is None:
            deadline = deadline.replace(
                tzinfo=timezone.utc
            )

        seconds = (
            deadline
            - datetime.now(timezone.utc)
        ).total_seconds()

        return max(0.25, seconds)

    except (ValueError, TypeError, OverflowError):
        return fallback


def _record_metric(
    *,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    latency_ms: int,
    waited_ms: int,
    error_type: str | None = None,
) -> None:
    """Telemetry failures must not invalidate provider results."""

    try:
        record_llm_usage(
            model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=latency_ms,
            waited_ms=waited_ms,
            error_type=error_type,
        )

    except Exception as exc:
        logger.warning(
            "LLM metrics unavailable: %s",
            type(exc).__name__,
        )


def _valid_token_count(
    value,
) -> bool:

    return (
        isinstance(value, int)
        and not isinstance(value, bool)
        and value >= 0
    )


async def chat(
    messages: list[dict[str, str]],
    *,
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> LLMResult:

    settings = get_settings()

    model_name = (
        model or settings.groq_model
    )

    cap = (
        settings.llm_max_tokens
        if max_tokens is None
        else max_tokens
    )

    if (
        isinstance(cap, bool)
        or not isinstance(cap, int)
        or cap <= 0
    ):
        raise ValueError(
            "max_tokens must be a positive integer"
        )

    if not messages:
        raise ValueError(
            "At least one message is required"
        )

    retries = settings.groq_max_retries

    if retries < 0:
        raise ValueError(
            "Retry count cannot be negative"
        )

    estimated_prompt = sum(
        estimate_tokens(message["content"]) + 4
        for message in messages
    )

    reserved = estimated_prompt + cap

    total_waited_ms = 0

    for attempt in range(1, retries + 2):

        ensure_budget()

        try:
            with reserve_budget(reserved):

                result = await _execute_chat(
                    messages=messages,
                    model_name=model_name,
                    temperature=temperature,
                    cap=cap,
                    reserved=reserved,
                    attempt=attempt,
                )

            if total_waited_ms:
                return result.model_copy(
                    update={
                        "waited_ms": (
                            result.waited_ms
                            + total_waited_ms
                        )
                    }
                )

            return result

        except GroqError as exc:

            if _status_code(exc) != 429:
                raise

            if attempt > retries:
                raise

            cooldown = (
                get_limiter()
                .cooldown_remaining
            )

            if cooldown > MAX_RETRY_WAIT_SECONDS:

                logger.warning(
                    "Provider cooldown exceeds retry "
                    "wait limit: attempt=%d",
                    attempt,
                )

                raise

            total_waited_ms += getattr(
                exc,
                "_legalmind_waited_ms",
                0,
            )

            logger.warning(
                "Groq throttled request: "
                "attempt=%d/%d cooldown_ms=%d",
                attempt,
                retries + 1,
                int(cooldown * 1000),
            )

            # The next acquire() respects the
            # shared cooldown and token reservations.

    raise RuntimeError(
        "Unexpected provider retry termination"
    )


async def _execute_chat(
    *,
    messages: list[dict[str, str]],
    model_name: str,
    temperature: float | None,
    cap: int,
    reserved: int,
    attempt: int = 1,
) -> LLMResult:

    settings = get_settings()
    client = _get_client()
    limiter = get_limiter()

    extra: dict = {}

    if settings.llm_reasoning_effort:
        extra["reasoning_effort"] = (
            settings.llm_reasoning_effort
        )

    async with trace_llm_call(
        model_name
    ) as span:

        span.set_attribute(
            "llm.retry_attempt",
            attempt,
        )

        span.set_attribute(
            "llm.reserved_tokens",
            reserved,
        )

        wait_started = time.perf_counter()

        ticket = await limiter.acquire(
            reserved
        )

        waited_ms = _elapsed_ms(
            wait_started
        )

        span.set_attribute(
            "llm.waited_ms",
            waited_ms,
        )

        started = time.perf_counter()

        prompt_tokens = 0
        completion_tokens = 0

        usage_known = False
        accounted = False

        try:
            response = (
                await client.chat.completions.create(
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
            )

            latency_ms = _elapsed_ms(
                started
            )

            usage = response.usage

            if (
                usage is not None
                and _valid_token_count(
                    usage.prompt_tokens
                )
                and _valid_token_count(
                    usage.completion_tokens
                )
            ):

                prompt_tokens = (
                    usage.prompt_tokens
                )

                completion_tokens = (
                    usage.completion_tokens
                )

                usage_known = True

                limiter.reconcile(
                    ticket,
                    prompt_tokens
                    + completion_tokens,
                )

                record_usage(
                    prompt_tokens,
                    completion_tokens,
                    latency_ms,
                )

            else:

                # Retain the limiter reservation and
                # charge the conservative budget estimate.
                record_unknown_usage(
                    reserved,
                    latency_ms,
                )

                logger.warning(
                    "Provider token usage unavailable"
                )

            accounted = True

            if not response.choices:
                raise RuntimeError(
                    "Provider returned no choices"
                )

            choice = response.choices[0]

            result = LLMResult(
                text=choice.message.content or "",
                model=response.model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                latency_ms=latency_ms,
                finish_reason=choice.finish_reason,
                waited_ms=waited_ms,
                usage_known=usage_known,
            )

        except (asyncio.CancelledError, Exception) as exc:

            latency_ms = _elapsed_ms(
                started
            )

            status = _status_code(exc)

            if not accounted:

                if status == 429:

                    # Request was rejected. Record the
                    # attempt without inventing billed usage.
                    record_usage(
                        0,
                        0,
                        latency_ms,
                    )

                else:

                    # The provider may have processed
                    # a failed or cancelled request.
                    record_unknown_usage(
                        reserved,
                        latency_ms,
                    )

            if status == 429:

                delay = _retry_delay(
                    exc,
                    attempt,
                )

                limiter.defer(delay)

                span.set_attribute(
                    "llm.cooldown_ms",
                    int(delay * 1000),
                )

                # Keep the local TPM reservation because
                # the provider may count rejected attempts.
                try:
                    setattr(
                        exc,
                        "_legalmind_waited_ms",
                        waited_ms,
                    )
                except Exception:
                    pass

            span.set_attribute(
                "llm.duration_ms",
                latency_ms,
            )

            span.set_attribute(
                "llm.usage_known",
                usage_known,
            )

            if status is not None:
                span.set_attribute(
                    "http.response.status_code",
                    status,
                )

            _record_metric(
                model=model_name,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                latency_ms=latency_ms,
                waited_ms=waited_ms,
                error_type=type(exc).__name__,
            )

            logger.warning(
                "LLM attempt failed: "
                "model=%s attempt=%d type=%s status=%s "
                "waited_ms=%d latency_ms=%d",
                model_name,
                attempt,
                type(exc).__name__,
                status,
                waited_ms,
                latency_ms,
            )

            raise

        span.set_attribute(
            "llm.prompt_tokens",
            prompt_tokens,
        )

        span.set_attribute(
            "llm.completion_tokens",
            completion_tokens,
        )

        span.set_attribute(
            "llm.total_tokens",
            prompt_tokens + completion_tokens,
        )

        span.set_attribute(
            "llm.duration_ms",
            latency_ms,
        )

        span.set_attribute(
            "llm.usage_known",
            usage_known,
        )

        if result.finish_reason:

            finish_reason = (
                result.finish_reason
                if result.finish_reason in SAFE_FINISH_REASONS
                else "unknown"
            )

            span.set_attribute(
                "llm.finish_reason",
                finish_reason,
            )

    _record_metric(
        model=result.model,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        latency_ms=result.latency_ms,
        waited_ms=result.waited_ms,
    )

    logger.info(
        "LLM completed: model=%s attempt=%d "
        "prompt_tokens=%d completion_tokens=%d "
        "usage_known=%s latency_ms=%d waited_ms=%d",
        result.model,
        attempt,
        result.prompt_tokens,
        result.completion_tokens,
        result.usage_known,
        result.latency_ms,
        result.waited_ms,
    )

    return result
