"""OpenTelemetry SDK initialization, lifecycle, and in-process trace buffer.

Security rule: Never attach contract text, retrieved chunks, PII, prompts,
or API keys to OTel resources, spans, or metrics. Metadata only.
"""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass
from typing import Sequence

from opentelemetry import metrics, trace
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import (
    ConsoleMetricExporter,
    PeriodicExportingMetricReader,
)
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from app.observability.jaeger_client import safe_operation_name
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)

logger = logging.getLogger(__name__)


class InMemoryTraceBuffer(SpanExporter):
    """Stores the most recent finished spans in memory for built-in UI tracing."""

    def __init__(self, maxlen: int = 300) -> None:
        self._spans: deque[dict] = deque(maxlen=maxlen)

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        from app.observability.workload_metrics import record_completed_span

        for s in spans:
            ctx = s.context
            if not ctx:
                continue
            start_ns = s.start_time or 0
            end_ns = s.end_time or start_ns
            self._spans.append(
                {
                    "trace_id": format(ctx.trace_id, "032x"),
                    "span_id": format(ctx.span_id, "016x"),
                    "parent_span_id": format(s.parent.span_id, "016x") if s.parent else None,
                    "name": safe_operation_name(s.name, dict(s.attributes or {})),
                    "start_ns": start_ns,
                    "end_ns": end_ns,
                    "duration_ms": round(max(0, end_ns - start_ns) / 1_000_000, 2),
                    "status": s.status.status_code.name if s.status else "UNSET",
                    "attributes": dict(s.attributes) if s.attributes else {},
                }
            )
            try:
                record_completed_span(s)
            except Exception as exc:
                logger.warning("Workload metric aggregation failed: %s", type(exc).__name__)
        return SpanExportResult.SUCCESS

    def list_traces(self, limit: int = 30, *, start_ns: int | None = None, end_ns: int | None = None) -> list[dict]:
        by_trace: dict[str, list[dict]] = {}
        for span in tuple(self._spans):
            by_trace.setdefault(span["trace_id"], []).append(span)

        summaries: list[dict] = []
        for trace_id, group in by_trace.items():
            group.sort(key=lambda x: x["start_ns"])
            root = next((g for g in group if g["parent_span_id"] is None), group[0])
            min_start = min(g["start_ns"] for g in group)
            if start_ns is not None and min_start < start_ns:
                continue
            if end_ns is not None and min_start >= end_ns:
                continue
            max_end = max(g["end_ns"] for g in group)
            has_error = any(g["status"] == "ERROR" for g in group)
            summaries.append(
                {
                    "trace_id": trace_id,
                    "root_name": root["name"],
                    "duration_ms": round(max(0, max_end - min_start) / 1_000_000, 2),
                    "span_count": len(group),
                    "status": "ERROR" if has_error else "OK",
                    "start_ns": min_start,
                }
            )
        summaries.sort(key=lambda x: x["start_ns"], reverse=True)
        return summaries[:limit]

    def get_trace(self, trace_id: str) -> list[dict]:
        spans = [s for s in self._spans if s["trace_id"] == trace_id]
        if not spans:
            return []
        spans.sort(key=lambda x: x["start_ns"])
        base = spans[0]["start_ns"]
        return [
            {
                **s,
                "offset_ms": round(max(0, s["start_ns"] - base) / 1_000_000, 2),
            }
            for s in spans
        ]

    def clear(self) -> None:
        self._spans.clear()


_trace_buffer = InMemoryTraceBuffer()


def get_trace_buffer() -> InMemoryTraceBuffer:
    return _trace_buffer


@dataclass
class _TelemetryState:
    initialized: bool = False
    tracer_provider: TracerProvider | None = None
    meter_provider: MeterProvider | None = None


_state = _TelemetryState()


def is_initialized() -> bool:
    """Return True if OpenTelemetry providers have been initialized."""
    return _state.initialized


def init_opentelemetry(
    *,
    service_name: str = "legalmind-backend",
    environment: str = "development",
    service_version: str = "0.1.0",
    enable_console_export: bool = False,
    otlp_endpoint: str | None = None,
    enable_prometheus: bool = True,
    metric_export_interval_ms: int = 60_000,
) -> bool:
    """Initialize global OpenTelemetry TracerProvider and MeterProvider."""
    if _state.initialized:
        logger.debug("OpenTelemetry already initialized; skipping re-initialization.")
        return False

    resource = Resource.create(
        {
            "service.name": service_name,
            "deployment.environment": environment,
            "service.version": service_version,
        }
    )

    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(SimpleSpanProcessor(_trace_buffer))
    metric_readers = []

    if enable_console_export:
        tracer_provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
        metric_readers.append(
            PeriodicExportingMetricReader(
                ConsoleMetricExporter(),
                export_interval_millis=metric_export_interval_ms,
            )
        )

    if enable_prometheus:
        try:
            from opentelemetry.exporter.prometheus import PrometheusMetricReader

            metric_readers.append(PrometheusMetricReader())
        except ImportError:
            logger.warning("PrometheusMetricReader unavailable; install opentelemetry-exporter-prometheus.")

    if otlp_endpoint:
        try:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
                OTLPSpanExporter,
            )

            tracer_provider.add_span_processor(
                BatchSpanProcessor(
                    OTLPSpanExporter(endpoint=f"{otlp_endpoint.rstrip('/')}/v1/traces")
                )
            )
        except ImportError:
            logger.warning(
                "OTLP endpoint configured, but opentelemetry-exporter-otlp-proto-http is not installed."
            )

    meter_provider = MeterProvider(resource=resource, metric_readers=metric_readers)

    trace.set_tracer_provider(tracer_provider)
    metrics.set_meter_provider(meter_provider)

    _state.tracer_provider = tracer_provider
    _state.meter_provider = meter_provider
    _state.initialized = True

    logger.info(
        "OpenTelemetry initialized service=%s env=%s prometheus=%s otlp=%s",
        service_name,
        environment,
        enable_prometheus,
        bool(otlp_endpoint),
    )
    return True


def get_tracer(name: str) -> trace.Tracer:
    """Return a named OpenTelemetry Tracer."""
    return trace.get_tracer(name)


def get_meter(name: str) -> metrics.Meter:
    """Return a named OpenTelemetry Meter."""
    return metrics.get_meter(name)


def shutdown_opentelemetry() -> None:
    """Flush and shut down active OpenTelemetry providers cleanly."""
    if not _state.initialized:
        return

    if _state.tracer_provider is not None:
        _state.tracer_provider.shutdown()
    if _state.meter_provider is not None:
        _state.meter_provider.shutdown()

    _state.tracer_provider = None
    _state.meter_provider = None
    _state.initialized = False
    logger.info("OpenTelemetry shut down cleanly.")