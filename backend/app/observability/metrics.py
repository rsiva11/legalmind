
"""Core OpenTelemetry metrics for LegalMind.

Security rule: Record only non-sensitive metadata labels (endpoint, model,
source_type, status_code, error_type). Never attach contract text, prompts,
or PII as metric attributes.
"""

from __future__ import annotations

from dataclasses import dataclass

from opentelemetry.metrics import Counter, Histogram

from app.llm.model_config import calculate_cost_usd
from app.observability.monitoring import get_runtime_stats
from app.observability.opentelemetry import get_meter

_METER_NAME = "legalmind.metrics"


@dataclass
class _Instruments:
    request_count: Counter
    request_error_count: Counter
    request_latency_ms: Histogram
    retrieval_latency_ms: Histogram
    retrieval_top_score: Histogram
    llm_latency_ms: Histogram
    llm_waited_ms: Histogram
    llm_prompt_tokens: Counter
    llm_completion_tokens: Counter
    llm_total_tokens: Counter
    llm_error_count: Counter
    verification_failure_count: Counter
    human_review_count: Counter


_instruments: _Instruments | None = None


def _get_instruments() -> _Instruments:
    """Lazily bind instruments to the active MeterProvider."""
    global _instruments
    if _instruments is not None:
        return _instruments

    meter = get_meter(_METER_NAME)
    _instruments = _Instruments(
        request_count=meter.create_counter(
            "legalmind.api.requests",
            unit="1",
            description="Total API requests handled.",
        ),
        request_error_count=meter.create_counter(
            "legalmind.api.errors",
            unit="1",
            description="Total failed API requests (4xx/5xx or unhandled).",
        ),
        request_latency_ms=meter.create_histogram(
            "legalmind.api.latency_ms",
            unit="ms",
            description="API request latency in milliseconds.",
        ),
        retrieval_latency_ms=meter.create_histogram(
            "legalmind.rag.retrieval_latency_ms",
            unit="ms",
            description="RAG retrieval latency in milliseconds.",
        ),
        retrieval_top_score=meter.create_histogram(
            "legalmind.rag.top_score",
            unit="1",
            description="Top similarity score returned by retrieval.",
        ),
        llm_latency_ms=meter.create_histogram(
            "legalmind.llm.latency_ms",
            unit="ms",
            description="LLM provider call latency in milliseconds.",
        ),
        llm_waited_ms=meter.create_histogram(
            "legalmind.llm.waited_ms",
            unit="ms",
            description="Time spent waiting in the client-side TPM rate limiter.",
        ),
        llm_prompt_tokens=meter.create_counter(
            "legalmind.llm.prompt_tokens",
            unit="1",
            description="Total LLM prompt tokens consumed.",
        ),
        llm_completion_tokens=meter.create_counter(
            "legalmind.llm.completion_tokens",
            unit="1",
            description="Total LLM completion tokens consumed.",
        ),
        llm_total_tokens=meter.create_counter(
            "legalmind.llm.total_tokens",
            unit="1",
            description="Total LLM tokens consumed.",
        ),
        llm_error_count=meter.create_counter(
            "legalmind.llm.errors",
            unit="1",
            description="Total LLM call errors.",
        ),
        verification_failure_count=meter.create_counter(
            "legalmind.verification.failures",
            unit="1",
            description="Total verification gate failures.",
        ),
        human_review_count=meter.create_counter(
            "legalmind.human_review.total",
            unit="1",
            description="Total items routed to or resolved by human review.",
        ),
    )
    return _instruments


def reset_metrics() -> None:
    """Clear cached instruments (useful in tests when swapping MeterProvider)."""
    global _instruments
    _instruments = None


def record_request(
    *,
    endpoint: str,
    method: str,
    status_code: int,
    latency_ms: float,
) -> None:
    inst = _get_instruments()
    attrs = {
        "http.route": endpoint,
        "http.method": method,
        "http.status_code": status_code,
    }
    inst.request_count.add(1, attrs)
    inst.request_latency_ms.record(max(0.0, latency_ms), attrs)

    stats = get_runtime_stats()
    stats.api_requests += 1
    if status_code >= 400:
        inst.request_error_count.add(1, attrs)
        stats.api_errors += 1


def record_retrieval(
    *,
    source_type: str,
    latency_ms: float,
    hit_count: int,
    top_score: float | None = None,
    min_expected_score: float = 0.80,
) -> None:
    inst = _get_instruments()
    attrs = {
        "retrieval.source_type": source_type,
        "retrieval.has_hits": hit_count > 0,
    }
    inst.retrieval_latency_ms.record(max(0.0, latency_ms), attrs)

    if top_score is not None:
        inst.retrieval_top_score.record(
            top_score,
            {"retrieval.source_type": source_type},
        )

    stats = get_runtime_stats()
    stats.retrieval_calls += 1
    if hit_count == 0 or (
        top_score is not None and top_score < min_expected_score
    ):
        stats.retrieval_low_scores += 1


def record_llm_usage(
    *,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    latency_ms: float,
    waited_ms: float = 0.0,
    error_type: str | None = None,
) -> None:
    inst = _get_instruments()
    attrs = {"llm.model": model}

    inst.llm_latency_ms.record(max(0.0, latency_ms), attrs)

    if waited_ms > 0:
        inst.llm_waited_ms.record(waited_ms, attrs)

    if prompt_tokens > 0:
        inst.llm_prompt_tokens.add(prompt_tokens, attrs)

    if completion_tokens > 0:
        inst.llm_completion_tokens.add(completion_tokens, attrs)

    total = max(0, prompt_tokens) + max(0, completion_tokens)
    if total > 0:
        inst.llm_total_tokens.add(total, attrs)

    stats = get_runtime_stats()
    stats.llm_calls += 1
    stats.llm_total_latency_ms += max(0.0, latency_ms)
    stats.total_prompt_tokens += max(0, prompt_tokens)
    stats.total_completion_tokens += max(0, completion_tokens)

    call_cost = calculate_cost_usd(
        model,
        prompt_tokens,
        completion_tokens,
    )
    stats.total_estimated_cost_usd = round(
        stats.total_estimated_cost_usd + call_cost,
        6,
    )
    stats.cost_by_model[model] = round(
        stats.cost_by_model.get(model, 0.0) + call_cost,
        6,
    )

    if error_type:
        inst.llm_error_count.add(
            1,
            {
                "llm.model": model,
                "error.type": error_type,
            },
        )
        stats.llm_errors += 1


def record_verification_result(
    *,
    workflow: str,
    passed: bool,
    reason: str | None = None,
) -> None:
    stats = get_runtime_stats()
    stats.verification_runs += 1

    if passed:
        return

    stats.verification_failures += 1
    inst = _get_instruments()
    attrs = {"workflow.name": workflow}

    if reason:
        attrs["verification.reason"] = reason

    inst.verification_failure_count.add(1, attrs)


def record_human_review(
    *,
    decision: str,
    risk_level: str | None = None,
) -> None:
    inst = _get_instruments()
    attrs = {"review.decision": decision}

    if risk_level:
        attrs["risk.level"] = risk_level

    inst.human_review_count.add(1, attrs)
