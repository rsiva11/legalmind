
"""Secure distributed tracing helpers for LegalMind.

Only operational metadata is permitted on spans.
Contract content, prompts, credentials, personal information,
exception messages and stack traces must not be recorded.
"""

from __future__ import annotations

import asyncio
import math
import re

from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.trace import Span, Status, StatusCode

from app.observability.jaeger_client import SAFE_ATTRIBUTES
from app.observability.opentelemetry import get_tracer


_TRACER_NAME = "legalmind.tracing"

_Primitive = str | int | float | bool

_MAX_ATTRIBUTE_LENGTH = 128

_SAFE_IDENTIFIER = re.compile(
    r"^[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,127}$"
)


def get_current_trace_id() -> str | None:
    """Return the active 32-character hexadecimal trace ID."""

    span = trace.get_current_span()
    context = span.get_span_context()

    if not context or not context.is_valid:
        return None

    return format(context.trace_id, "032x")


def get_current_span_id() -> str | None:
    """Return the active 16-character hexadecimal span ID."""

    span = trace.get_current_span()
    context = span.get_span_context()

    if not context or not context.is_valid:
        return None

    return format(context.span_id, "016x")


def _safe_identifier(
    value: str,
    fallback: str = "unknown",
) -> str:
    """Reject arbitrary text from operational identifiers."""

    if not isinstance(value, str):
        return fallback

    if not _SAFE_IDENTIFIER.fullmatch(value):
        return fallback

    return value


def _safe_attribute_value(
    value: Any,
) -> _Primitive | None:
    """Accept bounded primitive operational metadata."""

    if isinstance(value, bool):
        return value

    if isinstance(value, int):
        if -(2**63) <= value < 2**63:
            return value
        return None

    if isinstance(value, float):
        return value if math.isfinite(value) else None

    if isinstance(value, str):
        if len(value) > _MAX_ATTRIBUTE_LENGTH:
            return None

        if not _SAFE_IDENTIFIER.fullmatch(value):
            return None

        return value

    return None


def safe_set_attributes(
    span: Span,
    attributes: dict[str, Any] | None,
) -> None:
    """Attach allowlisted operational metadata only."""

    if not attributes:
        return

    if not span.is_recording():
        return

    for key, value in attributes.items():
        if key not in SAFE_ATTRIBUTES:
            continue

        safe_value = _safe_attribute_value(value)

        if safe_value is not None:
            span.set_attribute(key, safe_value)


def _mark_span_error(
    span: Span,
    exc: BaseException,
) -> None:
    """Record exception type without sensitive exception content."""

    if not span.is_recording():
        return

    error_type = _safe_identifier(
        type(exc).__name__,
        fallback="UnknownError",
    )

    span.set_attribute(
        "error.type",
        error_type,
    )

    span.set_status(
        Status(
            StatusCode.ERROR,
            error_type,
        )
    )


def _mark_span_success(span: Span) -> None:
    """Mark successful spans without overwriting explicit errors."""

    if not span.is_recording():
        return

    span.set_status(
        Status(StatusCode.OK)
    )


@contextmanager
def trace_span(
    name: str,
    *,
    attributes: dict[str, _Primitive | None] | None = None,
) -> Iterator[Span]:
    """Create a synchronous span with sanitized error handling."""

    tracer = get_tracer(_TRACER_NAME)

    with tracer.start_as_current_span(
        _safe_identifier(name, "operation.unknown"),
        record_exception=False,
        set_status_on_exception=False,
    ) as span:

        safe_set_attributes(
            span,
            attributes,
        )

        try:
            yield span

        except asyncio.CancelledError as exc:
            _mark_span_error(span, exc)
            raise

        except BaseException as exc:
            _mark_span_error(span, exc)
            raise


@asynccontextmanager
async def trace_async_span(
    name: str,
    *,
    attributes: dict[str, _Primitive | None] | None = None,
) -> AsyncIterator[Span]:
    """Create an asynchronous span with sanitized error handling."""

    with trace_span(
        name,
        attributes=attributes,
    ) as span:
        yield span


@asynccontextmanager
async def trace_workflow(
    workflow_name: str,
    *,
    request_id: str | None = None,
    document_id: str | None = None,
) -> AsyncIterator[Span]:
    """Trace a LegalMind orchestration workflow."""

    workflow_name = _safe_identifier(
        workflow_name,
        "unknown",
    )

    async with trace_async_span(
        f"workflow.{workflow_name}",
        attributes={
            "workflow.name": workflow_name,
            "request.id": request_id,
            "document.id": document_id,
        },
    ) as span:
        yield span


@asynccontextmanager
async def trace_agent(
    agent_name: str,
    *,
    operation: str = "run",
) -> AsyncIterator[Span]:
    """Trace an individual specialized agent."""

    agent_name = _safe_identifier(
        agent_name,
        "unknown",
    )

    operation = _safe_identifier(
        operation,
        "run",
    )

    async with trace_async_span(
        f"agent.{agent_name}",
        attributes={
            "agent.name": agent_name,
            "agent.operation": operation,
        },
    ) as span:
        yield span


@asynccontextmanager
async def trace_retrieval(
    source_type: str,
    *,
    top_k: int | None = None,
) -> AsyncIterator[Span]:
    """Trace contract or statutory knowledge retrieval."""

    source_type = _safe_identifier(
        source_type,
        "unknown",
    )

    async with trace_async_span(
        f"rag.retrieve.{source_type}",
        attributes={
            "retrieval.source_type": source_type,
            "retrieval.top_k": top_k,
        },
    ) as span:
        yield span


@asynccontextmanager
async def trace_llm_call(
    model: str,
    *,
    operation: str = "chat",
) -> AsyncIterator[Span]:
    """Trace an LLM provider operation."""

    async with trace_async_span(
        "llm.call",
        attributes={
            "llm.model": model,
            "llm.operation": operation,
        },
    ) as span:
        yield span


@asynccontextmanager
async def trace_db_operation(
    collection: str,
    *,
    operation: str,
) -> AsyncIterator[Span]:
    """Trace a MongoDB repository operation."""

    collection = _safe_identifier(
        collection,
        "unknown",
    )

    operation = _safe_identifier(
        operation,
        "unknown",
    )

    async with trace_async_span(
        f"db.{collection}.{operation}",
        attributes={
            "db.system": "mongodb",
            "db.collection": collection,
            "db.operation": operation,
        },
    ) as span:
        yield span
