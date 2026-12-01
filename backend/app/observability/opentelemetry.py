"""OpenTelemetry SDK initialization and lifecycle management for LegalMind.

Security rule: Never attach contract text, retrieved chunks, PII, prompts,
or API keys to OTel resources, spans, or metrics. Metadata only.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from opentelemetry import metrics, trace
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import (
    ConsoleMetricExporter,
    PeriodicExportingMetricReader,
)
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
)

logger = logging.getLogger(__name__)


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