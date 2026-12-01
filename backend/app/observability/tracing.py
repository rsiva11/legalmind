"""Distributed tracing helpers for LegalMind.

Security rule: Only metadata attributes are permitted on spans.
Never attach contract text, retrieved chunks, prompts, PII, or secrets.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.trace import Span, Status, StatusCode

from app.observability.opentelemetry import get_tracer

_TRACER_NAME = "legalmind.tracing"

# Keys that must never be recorded on spans to protect confidentiality and PII.
_BLOCKED_ATTRIBUTE_KEYS = frozenset(
    {
        "text",
        "content",
        "prompt",
        "prompts",
        "chunk",
        "chunks",
        "contract_text",
        "document_text",
        "raw_text",
        "api_key",
        "secret",
        "password",
        "token",
        "pii",
        "email",
        "phone",
    }
)

_Primitive = str | int | float | bool


def get_current_trace_id() -> str | None:
    """Return the active 32-char hex trace_id, or None if no span is active."""
    span = trace.get_current_span()
    ctx = span.get_span_context()
    if not ctx or not ctx.is_valid:
        return None
    return format(ctx.trace_id, "032x")


def safe_set_attributes(span: Span, attributes: dict[str, Any] | None) -> None:
    """Attach only safe primitive metadata attributes to a span."""
    if not attributes:
        return
    for key, value in attributes.items():
        if value is None:
            continue
        normalized = key.lower().split(".")[-1]
        if normalized in _BLOCKED_ATTRIBUTE_KEYS or key.lower() in _BLOCKED_ATTRIBUTE_KEYS:
            continue
        if isinstance(value, (str, int, float, bool)):
            span.set_attribute(key, value)


def _mark_span_error(span: Span, exc: BaseException) -> None:
    error_type = type(exc).__name__
    span.set_attribute("error.type", error_type)
    span.set_status(Status(StatusCode.ERROR, error_type))


@contextmanager
def trace_span(
    name: str,
    *,
    attributes: dict[str, _Primitive | None] | None = None,
) -> Iterator[Span]:
    """Synchronous span context manager with safe metadata and error handling."""
    tracer = get_tracer(_TRACER_NAME)
    with tracer.start_as_current_span(name) as span:
        safe_set_attributes(span, attributes)
        try:
            yield span
        except BaseException as exc:
            _mark_span_error(span, exc)
            raise


@asynccontextmanager
async def trace_async_span(
    name: str,
    *,
    attributes: dict[str, _Primitive | None] | None = None,
) -> AsyncIterator[Span]:
    """Async span context manager with safe metadata and error handling."""
    tracer = get_tracer(_TRACER_NAME)
    with tracer.start_as_current_span(name) as span:
        safe_set_attributes(span, attributes)
        try:
            yield span
        except BaseException as exc:
            _mark_span_error(span, exc)
            raise


@asynccontextmanager
async def trace_workflow(
    workflow_name: str,
    *,
    request_id: str | None = None,
    document_id: str | None = None,
) -> AsyncIterator[Span]:
    """Trace a top-level LegalMind orchestration workflow."""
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
    """Trace an individual specialized agent execution."""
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
    """Trace a RAG / knowledge retrieval step."""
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
    """Trace an LLM provider call (e.g., Groq)."""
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
    async with trace_async_span(
        f"db.{collection}.{operation}",
        attributes={
            "db.system": "mongodb",
            "db.collection": collection,
            "db.operation": operation,
        },
    ) as span:
        yield span