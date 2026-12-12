"""Bounded, privacy-safe business workflow metrics derived from finished SDK spans.

All counters are process-lifetime, not persistent historical business totals.
Never use tenant IDs, user IDs, document IDs or request IDs as metric labels.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from threading import Lock
from typing import Any

from app.observability.opentelemetry import get_meter

_VALID_STATUSES = frozenset({"completed", "failed", "timed_out"})
_VALID_WORKFLOWS = frozenset({
    "full_analysis", "document_qa", "legal_question",
    "contract_analysis", "risk_analysis", "compliance",
    "research", "summary", "verification",
})


def _duration(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) and value >= 0 else None


def _quantile(values: deque[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = math.ceil(percentile * len(ordered)) - 1
    return round(ordered[max(0, index)], 2)


@dataclass
class _WorkloadState:
    job_runs: int = 0
    job_completions: int = 0
    job_failures: int = 0
    job_timeouts: int = 0
    workflow_runs: int = 0
    telemetry_named_spans: int = 0
    telemetry_unnamed_spans: int = 0
    queue_sum_ms: float = 0.0
    queue_samples: int = 0
    execution_sum_ms: float = 0.0
    execution_samples: int = 0
    end_to_end_sum_ms: float = 0.0
    end_to_end_samples: int = 0
    persistence_sum_ms: float = 0.0
    persistence_samples: int = 0
    recent_execution_ms: deque[float] = field(
        default_factory=lambda: deque(maxlen=1024)
    )


_lock = Lock()
_state = _WorkloadState()
_instruments: tuple[Any, ...] | None = None


def _get_instruments() -> tuple[Any, ...]:
    global _instruments
    if _instruments is None:
        meter = get_meter("legalmind.workload")
        _instruments = (
            meter.create_counter(
                "legalmind.job.executions",
                unit="1",
                description="Finished legal workflow jobs.",
            ),
            meter.create_histogram(
                "legalmind.job.execution_ms",
                unit="ms",
                description="Execution time of legal workflow jobs.",
            ),
            meter.create_histogram(
                "legalmind.job.queue_wait_ms",
                unit="ms",
                description="Time workflow jobs spend queued.",
            ),
            meter.create_histogram(
                "legalmind.job.end_to_end_ms",
                unit="ms",
                description="Time from job creation through completion.",
            ),
            meter.create_counter(
                "legalmind.workflow.executions",
                unit="1",
                description="Completed workflow tracing spans.",
            ),
        )
    return _instruments


def record_completed_span(span: Any) -> None:
    """Count only ended SDK spans; never inspect contract data."""
    name = str(span.name or "")
    attrs = span.attributes or {}
    named = name not in {"", "unknown", "operation.unknown", "operation.unnamed"}

    if name != "job.execute" and not name.startswith("workflow."):
        with _lock:
            if named:
                _state.telemetry_named_spans += 1
            else:
                _state.telemetry_unnamed_spans += 1
        return

    workflow = str(attrs.get("workflow.name") or "other")
    if workflow not in _VALID_WORKFLOWS:
        workflow = "other"

    if name.startswith("workflow."):
        with _lock:
            _state.workflow_runs += 1
            if named:
                _state.telemetry_named_spans += 1
            else:
                _state.telemetry_unnamed_spans += 1
        _get_instruments()[4].add(1, {"workflow.name": workflow})
        return

    status = str(attrs.get("job.status") or "unknown").lower()
    if status not in _VALID_STATUSES:
        status = "unknown"
    queue_ms = _duration(attrs.get("job.queue_wait_ms"))
    execution_ms = _duration(attrs.get("job.execution_ms"))
    total_ms = _duration(attrs.get("job.end_to_end_ms"))
    persistence_ms = _duration(attrs.get("job.terminal_persistence_ms"))
    safe_labels = {"workflow.name": workflow, "job.status": status}

    with _lock:
        _state.job_runs += 1
        _state.telemetry_named_spans += int(named)
        _state.telemetry_unnamed_spans += int(not named)
        if status == "completed":
            _state.job_completions += 1
        elif status == "failed":
            _state.job_failures += 1
        elif status == "timed_out":
            _state.job_timeouts += 1
        if queue_ms is not None:
            _state.queue_sum_ms += queue_ms
            _state.queue_samples += 1
        if execution_ms is not None:
            _state.execution_sum_ms += execution_ms
            _state.execution_samples += 1
            _state.recent_execution_ms.append(execution_ms)
        if total_ms is not None:
            _state.end_to_end_sum_ms += total_ms
            _state.end_to_end_samples += 1
        if persistence_ms is not None:
            _state.persistence_sum_ms += persistence_ms
            _state.persistence_samples += 1

    jobs, executions, queued, end_to_end, _ = _get_instruments()
    jobs.add(1, safe_labels)
    if execution_ms is not None:
        executions.record(execution_ms, safe_labels)
    if queue_ms is not None:
        queued.record(queue_ms, safe_labels)
    if total_ms is not None:
        end_to_end.record(total_ms, safe_labels)


def workload_metrics_snapshot() -> dict[str, float | int]:
    with _lock:
        s = _state
        total_spans = s.telemetry_named_spans + s.telemetry_unnamed_spans
        return {
            "job_runs": s.job_runs,
            "job_completions": s.job_completions,
            "job_failures": s.job_failures,
            "job_timeouts": s.job_timeouts,
            "job_success_rate": round(
                s.job_completions / s.job_runs, 4
            ) if s.job_runs else 0.0,
            "job_avg_queue_ms": round(
                s.queue_sum_ms / s.queue_samples, 2
            ) if s.queue_samples else 0.0,
            "job_avg_execution_ms": round(
                s.execution_sum_ms / s.execution_samples, 2
            ) if s.execution_samples else 0.0,
            "job_p95_execution_ms": _quantile(s.recent_execution_ms, 0.95),
            "job_avg_end_to_end_ms": round(
                s.end_to_end_sum_ms / s.end_to_end_samples, 2
            ) if s.end_to_end_samples else 0.0,
            "job_avg_persistence_ms": round(
                s.persistence_sum_ms / s.persistence_samples, 2
            ) if s.persistence_samples else 0.0,
            "workflow_runs": s.workflow_runs,
            "telemetry_named_spans": s.telemetry_named_spans,
            "telemetry_unnamed_spans": s.telemetry_unnamed_spans,
            "telemetry_span_name_rate": round(
                s.telemetry_named_spans / total_spans, 4
            ) if total_spans else 0.0,
        }
