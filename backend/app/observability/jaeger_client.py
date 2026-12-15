"""Read-only Jaeger trace retrieval with restricted metadata."""

from __future__ import annotations

import math
import re

from typing import Any

import httpx


TRACE_ID_PATTERN = re.compile(
    r"^[a-f0-9]{32}$"
)

SAFE_IDENTIFIER = re.compile(
    r"^[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,127}$"
)
SAFE_ROUTE = re.compile(r"^/[A-Za-z0-9_./{}:-]{0,159}$")
HTTP_NAME = re.compile(
    r"^(?:(?:HTTP|FastAPI)\s+)?"
    r"(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|TRACE)"
    r"(?:\s+.*)?$",
    re.IGNORECASE,
)


def _safe_route(value: Any) -> str | None:
    """Accept framework route templates, never unsanitized request URLs."""
    if isinstance(value, str) and SAFE_ROUTE.fullmatch(value):
        return value
    return None


def safe_operation_name(
    value: Any,
    tags: dict[str, Any] | None = None,
) -> str:
    """Preserve low-cardinality operation names without exposing URL parameters."""
    if isinstance(value, str):
        raw = value.strip()
        if SAFE_IDENTIFIER.fullmatch(raw):
            return raw
        match = HTTP_NAME.fullmatch(raw)
        if match:
            method = match.group(1).upper()
            route = _safe_route((tags or {}).get("http.route"))
            return f"HTTP {method} {route}" if route else f"HTTP {method}"
    method = (tags or {}).get("http.request.method") or (tags or {}).get("http.method")
    if isinstance(method, str) and method.upper() in {
        "GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "TRACE"
    }:
        route = _safe_route((tags or {}).get("http.route"))
        return f"HTTP {method.upper()} {route}" if route else f"HTTP {method.upper()}"
    return "operation.unnamed"


SAFE_ATTRIBUTES = frozenset({

    # Workflow diagnostics
    "workflow.name",
    "workflow.status",
    "workflow.steps",
    "workflow.total_tokens",
    "workflow.needs_human_review",

    # Correlation
    "request.id",
    "document.id",

    # Agent execution
    "agent.name",
    "agent.operation",
    "agent.status",
    "agent.duration_ms",
    "agent.llm_calls",
    "agent.tokens",
    "agent.uncertain_tokens",
    "agent.unknown_usage_calls",

    # Retrieval
    "retrieval.source_type",
    "retrieval.top_k",
    "retrieval.has_hits",

    # Provider execution
    "llm.model",
    "llm.operation",
    "llm.prompt_tokens",
    "llm.completion_tokens",
    "llm.total_tokens",
    "llm.duration_ms",
    "llm.latency_ms",
    "llm.waited_ms",
    "llm.reserved_tokens",
    "llm.retry_attempt",
    "llm.cooldown_ms",
    "llm.finish_reason",
    "llm.usage_known",

    # Database
    "db.system",
    "db.collection",
    "db.operation",

    # Errors and HTTP
    "error.type",
    "http.request.method",
    "http.response.status_code",
    "http.method",
    "http.status_code",

    "check.source",
    "http.route",
    "job.status",
    "job.queue_wait_ms",
    "job.execution_ms",
    "job.end_to_end_ms",
    "job.terminal_persistence_ms",
})


class JaegerUnavailableError(RuntimeError):
    """Jaeger could not provide a valid response."""


def _safe_identifier(
    value: Any,
    fallback: str = "unknown",
) -> str:

    if (
        isinstance(value, str)
        and SAFE_IDENTIFIER.fullmatch(value)
    ):
        return value

    return fallback


def _safe_value(
    value: Any,
) -> str | int | float | bool | None:

    if isinstance(value, bool):
        return value

    if isinstance(value, int):
        return (
            value
            if -(2**63) <= value < 2**63
            else None
        )

    if isinstance(value, float):
        return (
            value
            if math.isfinite(value)
            else None
        )

    if isinstance(value, str):

        if SAFE_IDENTIFIER.fullmatch(value):
            return value

    return None


def _attributes(
    tags: dict[str, Any],
) -> dict[str, Any]:

    result = {}

    for key, value in tags.items():

        if key not in SAFE_ATTRIBUTES:
            continue

        sanitized = _safe_route(value) if key == "http.route" else _safe_value(value)

        if sanitized is not None:
            result[key] = sanitized

    return result


class JaegerTraceClient:

    def __init__(
        self,
        base_url: str,
        timeout_seconds: float = 5.0,
    ) -> None:

        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds

    async def get_trace(
        self,
        trace_id: str,
    ) -> list[dict[str, Any]]:

        if (
            not isinstance(trace_id, str)
            or not TRACE_ID_PATTERN.fullmatch(trace_id)
            or int(trace_id, 16) == 0
        ):
            raise ValueError(
                "Invalid trace ID"
            )

        try:

            async with httpx.AsyncClient(
                timeout=self._timeout,
                follow_redirects=False,
                trust_env=False,
            ) as client:

                response = await client.get(
                    (
                        f"{self._base_url}"
                        f"/api/traces/{trace_id}"
                    ),
                    headers={
                        "Accept": "application/json"
                    },
                )

            if response.status_code == 404:
                return []

            response.raise_for_status()

            payload = response.json()

            if not isinstance(payload, dict):
                raise ValueError(
                    "Invalid Jaeger response"
                )

            if payload.get("errors"):
                raise ValueError(
                    "Jaeger query failed"
                )

            traces = payload.get("data")

            if not isinstance(traces, list):
                raise ValueError(
                    "Invalid trace collection"
                )

            for item in traces:

                if not isinstance(item, dict):
                    continue

                if item.get("traceID") == trace_id:
                    spans = self._normalize_trace(item)
                    if not spans:
                        raise ValueError("Jaeger returned a trace without spans")
                    return spans

            if traces:
                raise ValueError("Jaeger returned an unrelated trace")
            return []

        except (
            httpx.HTTPError,
            ValueError,
            TypeError,
            AttributeError,
            KeyError,
            OverflowError,
        ) as exc:

            raise JaegerUnavailableError(
                "Jaeger trace retrieval unavailable"
            ) from exc

    async def search_traces(self, service: str, start_ns: int, end_ns: int, limit: int) -> list[dict[str, Any]]:
        """Query Jaeger retention by service and absolute UTC microsecond bounds."""
        if not service or not 1 <= limit <= 100 or start_ns >= end_ns:
            raise ValueError("Invalid trace history query")
        try:
            async with httpx.AsyncClient(timeout=self._timeout, follow_redirects=False, trust_env=False) as client:
                response = await client.get(
                    f"{self._base_url}/api/traces",
                    params={"service": service, "start": start_ns // 1000,
                            "end": end_ns // 1000, "limit": limit},
                    headers={"Accept": "application/json"},
                )
                response.raise_for_status()
                payload = response.json()
            if not isinstance(payload, dict) or payload.get("errors") or not isinstance(payload.get("data"), list):
                raise ValueError("Invalid trace history response")
            summaries = []
            for item in payload["data"][:limit]:
                if not isinstance(item, dict) or not TRACE_ID_PATTERN.fullmatch(str(item.get("traceID", ""))):
                    continue
                spans = self._normalize_trace(item)
                if not spans:
                    continue
                started = min(span["start_ns"] for span in spans)
                if not start_ns <= started < end_ns:
                    continue
                ended = max(span["end_ns"] for span in spans)
                root = next((span for span in spans if not span["parent_span_id"]), spans[0])
                summaries.append({"trace_id": item["traceID"], "root_name": root["name"],
                                  "start_ns": started, "duration_ms": round(max(0, ended-started)/1_000_000, 2),
                                  "span_count": len(spans), "status": "ERROR" if any(span["status"] == "ERROR" for span in spans) else "OK"})
            return summaries
        except (httpx.HTTPError, ValueError, TypeError, AttributeError, KeyError, OverflowError) as exc:
            raise JaegerUnavailableError("Jaeger trace history unavailable") from exc

    @staticmethod
    def _normalize_trace(
        trace: dict[str, Any],
    ) -> list[dict[str, Any]]:

        processes = (
            trace.get("processes") or {}
        )

        normalized: list[
            dict[str, Any]
        ] = []

        seen: set[str] = set()

        for span in trace.get("spans") or []:

            span_id = str(
                span["spanID"]
            )

            if span_id in seen:
                continue

            seen.add(span_id)

            tags = {
                tag["key"]: tag.get("value")
                for tag in span.get("tags") or []
                if (
                    isinstance(tag, dict)
                    and "key" in tag
                )
            }

            attributes = _attributes(
                tags
            )

            parent_id = None
            references = []

            for reference in (
                span.get("references") or []
            ):

                reference_type = (
                    reference.get("refType")
                )

                reference_trace = (
                    reference.get("traceID")
                )

                reference_span = (
                    reference.get("spanID")
                )

                references.append({
                    "type": reference_type,
                    "trace_id": reference_trace,
                    "span_id": reference_span,
                })

                if (
                    reference_type == "CHILD_OF"
                    and reference_trace == trace["traceID"]
                    and parent_id is None
                ):
                    parent_id = reference_span

            start_ns = (
                int(span["startTime"]) * 1000
            )

            duration_ns = max(
                0,
                int(span.get("duration", 0))
            ) * 1000

            process = processes.get(
                span.get("processID"),
                {},
            )

            status = str(
                tags.get(
                    "otel.status_code",
                    "UNSET",
                )
            ).upper()

            if (
                str(
                    tags.get("error", False)
                ).lower() == "true"
                or tags.get("agent.status")
                in {"failed", "cancelled"}
                or tags.get("workflow.status")
                == "failed"
            ):
                status = "ERROR"

            if status not in {
                "OK",
                "ERROR",
                "UNSET",
            }:
                status = "UNSET"

            normalized.append({
                "trace_id": trace["traceID"],

                "span_id": span_id,

                "parent_span_id": parent_id,

                "name": safe_operation_name(
                    span.get("operationName"), tags
                ),

                "service_name": _safe_identifier(
                    process.get("serviceName")
                ),

                "start_ns": start_ns,

                "end_ns": (
                    start_ns + duration_ns
                ),

                "duration_ms": round(
                    duration_ns / 1_000_000,
                    3,
                ),

                "status": status,

                "attributes": attributes,

                "references": references,
            })

        normalized.sort(
            key=lambda item: (
                item["start_ns"],
                item["span_id"],
            )
        )

        if not normalized:
            return []

        base = normalized[0]["start_ns"]

        for span in normalized:

            span["offset_ms"] = round(
                (
                    span["start_ns"] - base
                ) / 1_000_000,
                3,
            )

        return normalized
