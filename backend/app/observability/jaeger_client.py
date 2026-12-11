
"""Read-only Jaeger trace retrieval with restricted metadata exposure."""

from __future__ import annotations

import re
from typing import Any

import httpx

TRACE_ID_PATTERN = re.compile(r"^[a-f0-9]{32}$")

SAFE_ATTRIBUTES = frozenset({
    "workflow.name",
    "request.id",
    "document.id",
    "agent.name",
    "agent.operation",
    "retrieval.source_type",
    "retrieval.top_k",
    "llm.model",
    "llm.operation",
    "llm.prompt_tokens",
    "llm.completion_tokens",
    "llm.total_tokens",
    "llm.duration_ms",
    "db.system",
    "db.collection",
    "db.operation",
    "error.type",
    "http.request.method",
    "http.response.status_code",
    "http.method",
    "http.status_code",
    "check.source",
})


class JaegerUnavailableError(RuntimeError):
    """Jaeger could not provide a valid response."""


class JaegerTraceClient:
    """Retrieve and normalize traces from the configured Jaeger server."""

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
            not TRACE_ID_PATTERN.fullmatch(trace_id)
            or int(trace_id, 16) == 0
        ):
            raise ValueError("Invalid trace ID")

        try:
            async with httpx.AsyncClient(
                timeout=self._timeout,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                response = await client.get(
                    f"{self._base_url}/api/traces/{trace_id}",
                    headers={"Accept": "application/json"},
                )

            if response.status_code == 404:
                return []

            response.raise_for_status()
            payload = response.json()

            if not isinstance(payload, dict):
                raise ValueError("Invalid Jaeger response")

            if payload.get("errors"):
                raise ValueError("Jaeger returned query errors")

            traces = payload.get("data") or []

            if not isinstance(traces, list):
                raise ValueError("Invalid trace collection")

            for item in traces:
                if item.get("traceID") == trace_id:
                    return self._normalize_trace(item)

            return []

        except (
            httpx.HTTPError,
            ValueError,
            TypeError,
            AttributeError,
            KeyError,
        ) as exc:
            raise JaegerUnavailableError(
                "Jaeger trace retrieval unavailable"
            ) from exc

    @staticmethod
    def _normalize_trace(
        trace: dict[str, Any],
    ) -> list[dict[str, Any]]:
        processes = trace.get("processes") or {}
        normalized: list[dict[str, Any]] = []
        seen: set[str] = set()

        for span in trace.get("spans") or []:
            span_id = str(span["spanID"])

            if span_id in seen:
                continue

            seen.add(span_id)

            tags = {
                tag["key"]: tag.get("value")
                for tag in span.get("tags") or []
                if isinstance(tag, dict)
                and "key" in tag
            }

            attributes = {
                key: value
                for key, value in tags.items()
                if key in SAFE_ATTRIBUTES
                and isinstance(
                    value, (str, int, float, bool)
                )
            }

            parent_id = None
            references = []

            for reference in span.get("references") or []:
                reference_type = reference.get("refType")
                reference_trace = reference.get("traceID")
                reference_span = reference.get("spanID")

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

            start_ns = int(span["startTime"]) * 1000
            duration_ns = max(
                0, int(span.get("duration", 0))
            ) * 1000

            process = processes.get(
                span.get("processID"), {}
            )

            status = str(
                tags.get("otel.status_code", "UNSET")
            ).upper()

            if str(tags.get("error", False)).lower() == "true":
                status = "ERROR"

            if status not in {"OK", "ERROR", "UNSET"}:
                status = "UNSET"

            normalized.append({
                "trace_id": trace["traceID"],
                "span_id": span_id,
                "parent_span_id": parent_id,
                "name": str(
                    span.get("operationName") or "unknown"
                ),
                "service_name": process.get(
                    "serviceName", "unknown"
                ),
                "start_ns": start_ns,
                "end_ns": start_ns + duration_ns,
                "duration_ms": round(
                    duration_ns / 1_000_000, 3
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
                (span["start_ns"] - base) / 1_000_000,
                3,
            )

        return normalized
