"""Deterministic threshold alerts for LegalMind observability.

Security rule: Alerts report only rates, latencies, counts, and codes.
Never include contract text, prompts, or PII.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from app.observability.monitoring import RuntimeStats, get_runtime_stats

logger = logging.getLogger(__name__)

Severity = Literal["warning", "critical"]


class Alert(BaseModel):
    code: str
    severity: Severity
    message: str
    value: float
    threshold: float


@dataclass(frozen=True)
class AlertThresholds:
    min_samples: int = 5
    max_api_error_rate: float = 0.10
    max_llm_error_rate: float = 0.10
    max_avg_llm_latency_ms: float = 10_000.0
    max_agent_failure_rate: float = 0.15
    max_low_retrieval_rate: float = 0.30
    max_verification_failure_rate: float = 0.25


DEFAULT_THRESHOLDS = AlertThresholds()


def evaluate_alerts(
    stats: RuntimeStats | None = None,
    thresholds: AlertThresholds = DEFAULT_THRESHOLDS,
) -> list[Alert]:
    """Evaluate runtime stats against thresholds and return active alerts."""
    s = stats or get_runtime_stats()
    alerts: list[Alert] = []
    n = thresholds.min_samples

    if s.api_requests >= n and s.api_error_rate > thresholds.max_api_error_rate:
        alerts.append(
            Alert(
                code="HIGH_API_ERROR_RATE",
                severity="critical",
                message=f"API error rate {s.api_error_rate:.1%} exceeds {thresholds.max_api_error_rate:.0%}",
                value=round(s.api_error_rate, 4),
                threshold=thresholds.max_api_error_rate,
            )
        )

    if s.llm_calls >= n and s.llm_error_rate > thresholds.max_llm_error_rate:
        alerts.append(
            Alert(
                code="HIGH_LLM_ERROR_RATE",
                severity="critical",
                message=f"LLM provider error rate {s.llm_error_rate:.1%} exceeds {thresholds.max_llm_error_rate:.0%}",
                value=round(s.llm_error_rate, 4),
                threshold=thresholds.max_llm_error_rate,
            )
        )

    if s.llm_calls >= n and s.avg_llm_latency_ms > thresholds.max_avg_llm_latency_ms:
        alerts.append(
            Alert(
                code="HIGH_LLM_LATENCY",
                severity="warning",
                message=f"Average LLM latency {s.avg_llm_latency_ms:.0f} ms exceeds {thresholds.max_avg_llm_latency_ms:.0f} ms",
                value=round(s.avg_llm_latency_ms, 1),
                threshold=thresholds.max_avg_llm_latency_ms,
            )
        )

    if s.agent_runs >= n and s.agent_failure_rate > thresholds.max_agent_failure_rate:
        alerts.append(
            Alert(
                code="HIGH_AGENT_FAILURE_RATE",
                severity="critical",
                message=f"Agent failure rate {s.agent_failure_rate:.1%} exceeds {thresholds.max_agent_failure_rate:.0%}",
                value=round(s.agent_failure_rate, 4),
                threshold=thresholds.max_agent_failure_rate,
            )
        )

    if s.retrieval_calls >= n and s.low_retrieval_rate > thresholds.max_low_retrieval_rate:
        alerts.append(
            Alert(
                code="LOW_RETRIEVAL_SCORES",
                severity="warning",
                message=f"Low retrieval score rate {s.low_retrieval_rate:.1%} exceeds {thresholds.max_low_retrieval_rate:.0%}",
                value=round(s.low_retrieval_rate, 4),
                threshold=thresholds.max_low_retrieval_rate,
            )
        )

    if s.verification_runs >= n and s.verification_failure_rate > thresholds.max_verification_failure_rate:
        alerts.append(
            Alert(
                code="HIGH_VERIFICATION_FAILURE_RATE",
                severity="warning",
                message=f"Verification failure rate {s.verification_failure_rate:.1%} exceeds {thresholds.max_verification_failure_rate:.0%}",
                value=round(s.verification_failure_rate, 4),
                threshold=thresholds.max_verification_failure_rate,
            )
        )

    return alerts


def emit_alerts(
    stats: RuntimeStats | None = None,
    thresholds: AlertThresholds = DEFAULT_THRESHOLDS,
) -> list[Alert]:
    """Evaluate alerts and log each active alert at WARNING or ERROR level."""
    active = evaluate_alerts(stats=stats, thresholds=thresholds)
    for alert in active:
        if alert.severity == "critical":
            logger.error("ALERT [%s]: %s", alert.code, alert.message)
        else:
            logger.warning("ALERT [%s]: %s", alert.code, alert.message)
    return active