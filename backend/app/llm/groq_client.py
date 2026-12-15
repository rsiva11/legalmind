
"""Groq inference with cache-aware accounting and bounded retries."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import random
import time

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache

from groq import AsyncGroq, GroqError
from pydantic import BaseModel

from app.config import get_settings
from app.llm.rate_limiter import (
    RateLimitWaitExceeded,
    TokenRateLimiter,
)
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


MAX_RETRY_JITTER_SECONDS = 0.25

# Retry explicit transient HTTP responses only. Ambiguous network/timeout
# failures are not automatically replayed because inference may have run.
RETRYABLE_STATUS_CODES = frozenset({429, 502, 503, 504})


class LLMCallTimeout(TimeoutError):
    """The complete logical LLM call exceeded its deadline."""


class LLMProviderTimeout(TimeoutError):
    """One dispatched provider attempt exceeded its execution deadline."""


def _bounded_ms(seconds: float) -> int:
    """Keep extreme provider cooldown values within signed telemetry bounds."""
    return int(min(max(0.0, seconds), 2**53) * 1000)

SAFE_FINISH_REASONS = frozenset({
    "stop",
    "length",
    "tool_calls",
    "function_call",
    "content_filter",
})


class LLMResult(BaseModel):
    """Provider response and token accounting metadata."""

    text: str
    model: str

    prompt_tokens: int
    completion_tokens: int

    latency_ms: int

    finish_reason: str | None = None

    waited_ms: int = 0

    usage_known: bool = True

    cached_prompt_tokens: int = 0

    rate_limit_tokens: int | None = None


@lru_cache
def _get_client() -> AsyncGroq:
    """Reuse a single asynchronous Groq client."""

    settings = get_settings()

    if not settings.groq_api_key:
        raise RuntimeError(
            "GROQ_API_KEY is not configured"
        )

    return AsyncGroq(
        api_key=settings.groq_api_key,
        timeout=settings.groq_timeout_seconds,

        # Disable hidden SDK retries. Every attempt
        # must pass through application token accounting.
        max_retries=0,
    )


async def close_groq_client() -> None:
    """Close the shared SDK client after workers have stopped."""
    try:
        if _get_client.cache_info().currsize:
            async with asyncio.timeout(5):
                await _get_client().close()
    except Exception as exc:
        logger.warning("Groq client shutdown failed: %s", type(exc).__name__)
    finally:
        _get_client.cache_clear()
        get_limiter.cache_clear()


@lru_cache
def get_limiter() -> TokenRateLimiter:
    """Return the shared process-local TPM limiter."""

    settings = get_settings()

    limit = settings.groq_tpm_limit
    safety = settings.groq_tpm_safety

    if (
        isinstance(limit, bool)
        or not isinstance(limit, int)
        or limit < 0
    ):
        raise ValueError(
            "Groq TPM limit must be "
            "a non-negative integer"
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

    return (
        status
        if isinstance(status, int)
        else None
    )


def _fallback_retry_delay(
    attempt: int,
) -> float:
    """Apply bounded exponential backoff with jitter."""

    delay = min(
        30.0,
        float(
            2 ** min(attempt - 1, 5)
        ),
    )

    return delay + random.uniform(
        0.0,
        MAX_RETRY_JITTER_SECONDS,
    )


def _retry_delay(
    exc: BaseException,
    attempt: int,
) -> float:
    """Respect valid provider Retry-After headers."""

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
        return _fallback_retry_delay(
            attempt
        )

    milliseconds = headers.get(
        "retry-after-ms"
    )

    if milliseconds:

        try:
            seconds = float(
                milliseconds
            ) / 1000

            if (
                math.isfinite(seconds)
                and seconds >= 0
            ):
                return max(
                    0.25,
                    seconds,
                )

        except (ValueError, TypeError):
            pass

    value = headers.get(
        "retry-after"
    )

    if not value:
        return _fallback_retry_delay(
            attempt
        )

    try:

        seconds = float(value)

        if (
            math.isfinite(seconds)
            and seconds >= 0
        ):
            return max(
                0.25,
                seconds,
            )

    except (ValueError, TypeError):
        pass

    try:

        deadline = parsedate_to_datetime(
            value
        )

        if deadline.tzinfo is None:

            deadline = deadline.replace(
                tzinfo=timezone.utc
            )

        seconds = (
            deadline
            - datetime.now(timezone.utc)
        ).total_seconds()

        return max(
            0.25,
            seconds,
        )

    except (
        ValueError,
        TypeError,
        OverflowError,
    ):
        return _fallback_retry_delay(
            attempt
        )


def _record_metric(
    *,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    latency_ms: int,
    waited_ms: int,
    error_type: str | None = None,
) -> None:
    """Telemetry failures never invalidate inference."""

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
            "LLM metrics unavailable: "
            "error_type=%s",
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


def _cached_prompt_tokens(
    usage,
    prompt_tokens: int,
) -> int:
    """Extract provider-confirmed cached prompt tokens.

    Missing, malformed or inconsistent metadata never
    reduces local rate-limit accounting.
    """

    details = getattr(
        usage,
        "prompt_tokens_details",
        None,
    )

    if details is None:
        return 0

    if isinstance(details, dict):

        cached = details.get(
            "cached_tokens"
        )

    else:

        cached = getattr(
            details,
            "cached_tokens",
            None,
        )

    if cached is None:
        return 0

    if (
        not _valid_token_count(cached)
        or cached > prompt_tokens
    ):

        logger.warning(
            "Invalid provider prompt-cache metadata"
        )

        return 0

    return cached


def _validate_messages(
    messages: list[dict[str, str]],
) -> None:
    """Reject invalid textual messages before admission."""

    if not messages:
        raise ValueError(
            "At least one message is required"
        )

    for message in messages:

        if not isinstance(message, dict):
            raise TypeError(
                "Each message must be a dictionary"
            )

        if not isinstance(
            message.get("role"),
            str,
        ):
            raise ValueError(
                "Each message requires a valid role"
            )

        if not isinstance(
            message.get("content"),
            str,
        ):
            raise ValueError(
                "Each message requires textual content"
            )


def response_format_token_reservation(response_format: dict | None) -> int:
    """Conservatively estimate schema overhead; never assume cache hits."""
    if response_format is None:
        return 0
    return estimate_tokens(json.dumps(response_format, separators=(",", ":"), ensure_ascii=False)) + 16


async def chat(
    messages: list[dict[str, str]],
    *,
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    response_format: dict | None = None,
) -> LLMResult:
    """Execute an LLM operation with bounded provider retries.

    The request budget records complete provider-reported
    usage. The TPM limiter excludes only confirmed cached
    prompt tokens after successful provider processing.
    """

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

    _validate_messages(
        messages
    )

    retries = settings.groq_max_retries

    if (
        isinstance(retries, bool)
        or not isinstance(retries, int)
        or retries < 0
    ):
        raise ValueError(
            "Retry count must be a non-negative integer"
        )

    estimated_prompt = sum(
        estimate_tokens(
            message["content"]
        ) + 4
        for message in messages
    )

    reserved = (
        estimated_prompt + cap + response_format_token_reservation(response_format)
    )

    # The outer deadline includes FIFO admission, provider I/O, backoff and
    # all application-owned retries; workflow cancellation remains independent.
    deadline = asyncio.timeout(settings.groq_call_timeout_seconds)
    try:
        async with deadline:
            return await _chat_with_retries(
                settings=settings, messages=messages, model_name=model_name,
                temperature=temperature, cap=cap, reserved=reserved,
                retries=retries, response_format=response_format,
            )
    except TimeoutError:
        if deadline.expired():
            raise LLMCallTimeout("LLM call deadline exceeded") from None
        raise


async def _chat_with_retries(
    *, settings, messages: list[dict[str, str]], model_name: str,
    temperature: float | None, cap: int, reserved: int, retries: int,
    response_format: dict | None,
) -> LLMResult:
    total_waited_ms = 0
    retry_deadline: float | None = None
    last_error: GroqError | None = None

    for attempt in range(1, retries + 2):
        ensure_budget()
        admission_wait = settings.groq_admission_timeout_seconds
        if retry_deadline is not None:
            remaining = retry_deadline - time.monotonic()
            if remaining <= 0:
                assert last_error is not None
                raise last_error
            admission_wait = min(admission_wait, remaining)

        try:
            # A retry deadline covers subsequent admission AND provider execution.
            retry_scope = asyncio.timeout(
                None if retry_deadline is None else max(0.0, retry_deadline - time.monotonic())
            )
            async with retry_scope:
                with reserve_budget(reserved):
                    result = await _execute_chat(
                        messages=messages, model_name=model_name,
                        temperature=temperature, cap=cap, reserved=reserved,
                        attempt=attempt, max_wait_seconds=admission_wait,
                        **({"response_format": response_format} if response_format is not None else {}),
                    )
            return result.model_copy(update={"waited_ms": result.waited_ms + total_waited_ms})
        except RateLimitWaitExceeded:
            if last_error is not None:
                raise last_error from None
            raise
        except TimeoutError:
            if retry_scope.expired() and last_error is not None:
                raise last_error from None
            raise
        except GroqError as exc:
            status = _status_code(exc)
            if status not in RETRYABLE_STATUS_CODES or attempt > retries:
                raise
            last_error = exc
            if retry_deadline is None:
                retry_deadline = time.monotonic() + settings.groq_retry_timeout_seconds

            # 429 uses the process-wide cooldown already registered by the
            # failed attempt. Explicit gateway/service errors use local backoff.
            delay = (get_limiter().cooldown_remaining if status == 429
                     else _retry_delay(exc, attempt))
            remaining = retry_deadline - time.monotonic()
            if remaining <= 0 or delay >= remaining:
                logger.warning(
                    "Provider retry deadline exhausted: attempt=%d status=%s",
                    attempt, status,
                )
                raise

            total_waited_ms += getattr(exc, "_legalmind_waited_ms", 0)
            logger.warning(
                "Retryable Groq response: attempt=%d/%d status=%s delay_ms=%d",
                attempt, retries + 1, status, _bounded_ms(delay),
            )
            if status != 429:
                wait_started = time.perf_counter()
                # Outer call deadline and caller cancellation also bound sleep.
                async with asyncio.timeout(remaining):
                    await asyncio.sleep(delay)
                total_waited_ms += _elapsed_ms(wait_started)

    raise RuntimeError("Unexpected provider retry termination")


async def _execute_chat(
    *,
    messages: list[dict[str, str]],
    model_name: str,
    temperature: float | None,
    cap: int,
    reserved: int,
    attempt: int = 1,
    max_wait_seconds: float | None = None,
    response_format: dict | None = None,
) -> LLMResult:
    """Execute one observable and accounted provider attempt."""

    settings = get_settings()

    client = _get_client()

    limiter = get_limiter()

    extra: dict = {}
    if response_format is not None:
        extra["response_format"] = response_format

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

        try:

            estimated_wait = (
                limiter.estimate_wait(
                    reserved
                )
            )

            span.set_attribute(
                "llm.estimated_wait_ms",
                int(estimated_wait * 1000),
            )

            ticket = await limiter.acquire(
                reserved,
                max_wait_seconds=max_wait_seconds,
            )

        except (
            asyncio.CancelledError,
            Exception,
        ) as exc:

            waited_ms = _elapsed_ms(
                wait_started
            )

            span.set_attribute(
                "llm.waited_ms",
                waited_ms,
            )

            span.set_attribute(
                "llm.admission_failed",
                True,
            )

            logger.warning(
                "LLM admission failed: "
                "model=%s attempt=%d "
                "error_type=%s waited_ms=%d",
                model_name,
                attempt,
                type(exc).__name__,
                waited_ms,
            )

            # No provider request was dispatched.
            # Do not record fabricated provider usage.
            raise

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

        cached_tokens = 0

        rate_limit_tokens: int | None = None

        usage_known = False

        accounted = False

        try:

            # SDK transport timeouts are not necessarily a wall-clock bound.
            provider_scope = asyncio.timeout(settings.groq_timeout_seconds)
            try:
                async with provider_scope:
                    response = await client.chat.completions.create(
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
            except TimeoutError:
                if provider_scope.expired():
                    raise LLMProviderTimeout("Provider attempt deadline exceeded") from None
                raise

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

                cached_tokens = (
                    _cached_prompt_tokens(
                        usage,
                        prompt_tokens,
                    )
                )

                total_tokens = (
                    prompt_tokens
                    + completion_tokens
                )

                rate_limit_tokens = (
                    total_tokens
                    - cached_tokens
                )

                # Preserve the full request-wide usage
                # independently of provider TPM discounts.
                record_usage(
                    prompt_tokens,
                    completion_tokens,
                    latency_ms,
                )

                usage_known = True

                accounted = True

                # Only provider-confirmed cache hits
                # reduce the rate-limit reservation.
                limiter.reconcile(
                    ticket,
                    total_tokens,
                    cached_tokens=cached_tokens,
                )

            else:

                # Unknown usage must not restore budget
                # or release the original TPM reservation.
                record_unknown_usage(
                    reserved,
                    latency_ms,
                )

                accounted = True

                logger.warning(
                    "Provider token usage unavailable"
                )

            if not response.choices:
                raise RuntimeError(
                    "Provider returned no choices"
                )

            choice = response.choices[0]

            result = LLMResult(
                text=(
                    choice.message.content
                    or ""
                ),
                model=response.model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                latency_ms=latency_ms,
                finish_reason=choice.finish_reason,
                waited_ms=waited_ms,
                usage_known=usage_known,
                cached_prompt_tokens=cached_tokens,
                rate_limit_tokens=rate_limit_tokens,
            )

        except (
            asyncio.CancelledError,
            Exception,
        ) as exc:

            latency_ms = _elapsed_ms(
                started
            )

            status = _status_code(
                exc
            )

            if not accounted:

                if status == 429:

                    # Record a rejected provider attempt
                    # without inventing billable tokens.
                    record_usage(
                        0,
                        0,
                        latency_ms,
                    )

                else:

                    # A failed or cancelled request may
                    # have consumed provider resources.
                    record_unknown_usage(
                        reserved,
                        latency_ms,
                    )

                accounted = True

            if status == 429:

                delay = _retry_delay(
                    exc,
                    attempt,
                )

                limiter.defer(
                    delay
                )

                span.set_attribute(
                    "llm.cooldown_ms",
                    _bounded_ms(delay),
                )

            if status in RETRYABLE_STATUS_CODES:
                # Keep the local reservation because rejected or failed
                # requests can affect quotas.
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
                "model=%s attempt=%d type=%s "
                "status=%s waited_ms=%d latency_ms=%d",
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
            "llm.cached_prompt_tokens",
            cached_tokens,
        )

        if rate_limit_tokens is not None:

            span.set_attribute(
                "llm.rate_limit_tokens",
                rate_limit_tokens,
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
                if result.finish_reason
                in SAFE_FINISH_REASONS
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
        "LLM completed: "
        "model=%s attempt=%d "
        "prompt_tokens=%d completion_tokens=%d "
        "cached_prompt_tokens=%d rate_limit_tokens=%s "
        "usage_known=%s latency_ms=%d waited_ms=%d",
        result.model,
        attempt,
        result.prompt_tokens,
        result.completion_tokens,
        result.cached_prompt_tokens,
        result.rate_limit_tokens,
        result.usage_known,
        result.latency_ms,
        result.waited_ms,
    )

    return result
