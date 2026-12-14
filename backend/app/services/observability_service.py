"""Application observability and diagnostic services."""

from datetime import datetime
from typing import Any

from app.utils.date_window import date_window_query
from app.services.historical_observability import historical_job_snapshot

from app.config import get_settings
from app.database.mongodb import get_database
from app.llm.model_config import calculate_cost_usd
from app.observability.jaeger_client import (
    JaegerTraceClient,
    JaegerUnavailableError,
    SAFE_ATTRIBUTES,
)
from app.observability.monitoring import get_runtime_stats
from app.observability.opentelemetry import get_trace_buffer
from app.observability.tracing import (
    get_current_trace_id,
    trace_span,
)


class ObservabilityError(Exception):
    """Safe observability application error."""

    def __init__(
        self,
        status: int,
        message: str,
    ) -> None:
        super().__init__(message)

        self.status = status
        self.message = message


class ObservabilityService:
    """Coordinate application metrics and trace diagnostics."""

    @staticmethod
    def _estimate_tokens(
        tokens: int,
    ) -> tuple[int, int]:
        """Estimate prompt and completion token distribution."""

        tokens = max(0, tokens)

        prompt = int(tokens * 0.75)

        return prompt, tokens - prompt

    async def costs(self, window: tuple[datetime, datetime] | None = None) -> dict[str, Any]:
        """Return estimated LLM costs and token consumption."""

        if window is not None:
            return await historical_job_snapshot(window)

        settings = get_settings()
        stats = get_runtime_stats()
        db = get_database()

        cost_by_agent: dict[str, float] = {}
        tokens_by_agent: dict[str, int] = {}
        recent_jobs: list[dict] = []

        historical_tokens = 0
        historical_calls = 0

        query = {"status": "completed"}
        if window is not None:
            query.update(date_window_query("created_at", window))
        cursor = (
            db[settings.jobs_collection]
            .find(
                query,
                {
                    "_id": 1,
                    "workflow": 1,
                    "created_at": 1,
                    "result.steps": 1,
                },
            )
            .sort("created_at", -1)
        )
        if window is None:
            cursor = cursor.limit(50)

        async for document in cursor:
            steps = (
                (document.get("result") or {})
                .get("steps")
                or []
            )

            job_tokens = 0
            job_calls = 0

            for step in steps:
                tokens = max(
                    0,
                    int(step.get("tokens") or 0),
                )

                calls = max(
                    0,
                    int(step.get("llm_calls") or 0),
                )

                agent = step.get("agent") or "unknown"

                job_tokens += tokens
                job_calls += calls

                tokens_by_agent[agent] = (
                    tokens_by_agent.get(agent, 0)
                    + tokens
                )

                prompt, completion = self._estimate_tokens(
                    tokens,
                )

                cost_by_agent[agent] = (
                    cost_by_agent.get(agent, 0.0)
                    + calculate_cost_usd(
                        settings.groq_model,
                        prompt,
                        completion,
                    )
                )

            historical_tokens += job_tokens
            historical_calls += job_calls

            job_prompt, job_completion = (
                self._estimate_tokens(job_tokens)
            )

            if len(recent_jobs) < 10:
                recent_jobs.append({
                "job_id": document["_id"],
                "workflow": document.get("workflow"),
                "tokens": job_tokens,
                "llm_calls": job_calls,
                "estimated_cost_usd": calculate_cost_usd(
                    settings.groq_model,
                    job_prompt,
                    job_completion,
                ),
                "created_at": document.get("created_at"),
            })

        live_tokens = (
            stats.total_prompt_tokens
            + stats.total_completion_tokens
        )

        total_tokens = historical_tokens if window is not None else max(historical_tokens, live_tokens)

        if window is None and live_tokens >= historical_tokens:
            estimated_prompt = stats.total_prompt_tokens

            estimated_completion = (
                stats.total_completion_tokens
            )

            total_cost = (
                stats.total_estimated_cost_usd
                if stats.total_estimated_cost_usd > 0
                else calculate_cost_usd(
                    settings.groq_model,
                    estimated_prompt,
                    estimated_completion,
                )
            )

        else:
            (
                estimated_prompt,
                estimated_completion,
            ) = self._estimate_tokens(total_tokens)

            total_cost = calculate_cost_usd(
                settings.groq_model,
                estimated_prompt,
                estimated_completion,
            )

        return {
            "trace_id": get_current_trace_id(),
            "model": settings.groq_model,
            "total_llm_calls": historical_calls if window is not None else max(historical_calls, stats.llm_calls),
            "coverage": "completed_jobs_created_in_window" if window is not None else "legacy_snapshot",
            "window_start": window[0].isoformat() if window else None,
            "window_end": window[1].isoformat() if window else None,
            "prompt_tokens": estimated_prompt,
            "completion_tokens": estimated_completion,
            "total_tokens": total_tokens,
            "estimated_cost_usd": round(
                total_cost, 6,
            ),
            "cost_by_model_usd": (
                stats.cost_by_model
                if (
                    window is None
                    and live_tokens >= historical_tokens
                    and stats.cost_by_model
                )
                else {
                    settings.groq_model: round(
                        total_cost, 6,
                    ),
                }
            ),
            "cost_by_agent_usd": {
                agent: round(cost, 6)
                for agent, cost in cost_by_agent.items()
            },
            "tokens_by_agent": tokens_by_agent,
            "recent_jobs": recent_jobs[:10],
        }

    def trace_check(self) -> dict[str, Any]:
        """Emit a diagnostic child span."""

        with trace_span(
            "observability.trace_check",
            attributes={
                "check.source": "swagger",
            },
        ):
            trace_id = get_current_trace_id()

        return {
            "trace_id": trace_id,
            "status": "ok" if trace_id else "inactive",
        }

    def list_traces(
        self,
        limit: int = 30,
        window: tuple[datetime, datetime] | None = None,
    ):
        """Retrieve recent in-memory traces."""

        return get_trace_buffer().list_traces(limit, **({"start_ns": int(window[0].timestamp() * 1_000_000_000), "end_ns": int(window[1].timestamp() * 1_000_000_000)} if window else {}))

    async def trace_history(self, limit: int, window: tuple[datetime, datetime]):
        """Merge bounded local and retained Jaeger trace summaries by trace ID."""
        start_ns, end_ns = (int(value.timestamp() * 1_000_000) * 1000 for value in window)
        local = get_trace_buffer().list_traces(limit, start_ns=start_ns, end_ns=end_ns)
        settings = get_settings()
        client = JaegerTraceClient(settings.jaeger_query_url, settings.jaeger_query_timeout_seconds)
        remote_available = True
        try:
            remote = await client.search_traces(settings.app_name, start_ns, end_ns, limit)
        except JaegerUnavailableError:
            remote_available = False
            remote = []
        # Prefer the full remote trace when available. Re-check window after merging.
        merged = {item["trace_id"]: item for item in local}
        merged.update({item["trace_id"]: item for item in remote})
        records = sorted(
            (item for item in merged.values() if start_ns <= item["start_ns"] < end_ns),
            key=lambda item: (item["start_ns"], item["trace_id"]), reverse=True,
        )[:limit]
        return {"traces": records, "jaeger_available": remote_available,
                "window_start": window[0].isoformat(), "window_end": window[1].isoformat(),
                "limit": limit, "coverage": "retained_traces_only"}

    @staticmethod
    def _safe_attributes(
        attributes: dict,
    ) -> dict:
        """Expose only approved trace attributes."""

        return {
            key: value
            for key, value in attributes.items()
            if key in SAFE_ATTRIBUTES
            and isinstance(
                value,
                (str, int, float, bool),
            )
        }

    async def get_trace_waterfall(
        self,
        trace_id: str,
    ) -> dict[str, Any]:
        """Retrieve and merge local and Jaeger trace spans."""

        if (
            len(trace_id) != 32
            or any(
                char not in "0123456789abcdef"
                for char in trace_id
            )
            or trace_id == "0" * 32
        ):
            raise ObservabilityError(
                422,
                "Invalid trace ID",
            )

        settings = get_settings()

        client = JaegerTraceClient(
            base_url=settings.jaeger_query_url,
            timeout_seconds=(
                settings.jaeger_query_timeout_seconds
            ),
        )

        local_spans = get_trace_buffer().get_trace(
            trace_id,
        )

        jaeger_available = True

        try:
            remote_spans = await client.get_trace(
                trace_id,
            )

        except JaegerUnavailableError:
            jaeger_available = False
            remote_spans = []

        merged: dict[str, dict] = {}

        for span in local_spans:
            parent_id = span.get("parent_span_id")

            merged[span["span_id"]] = {
                **span,
                "service_name": settings.app_name,
                "attributes": self._safe_attributes(
                    span.get("attributes") or {},
                ),
                "references": (
                    [{
                        "type": "CHILD_OF",
                        "trace_id": trace_id,
                        "span_id": parent_id,
                    }]
                    if parent_id
                    else []
                ),
            }

        for span in remote_spans:
            remote = {
                **span,
                "attributes": self._safe_attributes(
                    span.get("attributes") or {},
                ),
            }
            existing = merged.get(span["span_id"])
            if existing is None:
                merged[span["span_id"]] = remote
                continue

            # The in-process SDK holds the original named span. Jaeger's
            # normalized representation must never replace it with "unknown".
            if existing.get("name") in {
                None, "", "unknown", "operation.unnamed", "operation.unknown"
            }:
                existing["name"] = remote.get("name") or existing.get("name")

            if existing.get("status") != "ERROR" and remote.get("status") == "ERROR":
                existing["status"] = "ERROR"

            existing["attributes"] = {
                **remote["attributes"],
                **existing["attributes"],
            }
            if not existing.get("references"):
                existing["references"] = remote.get("references") or []

        if not merged:
            raise ObservabilityError(
                404 if jaeger_available else 503,
                (
                    "Trace not found"
                    if jaeger_available
                    else "Trace storage temporarily unavailable"
                ),
            )

        spans = sorted(
            merged.values(),
            key=lambda item: (
                item["start_ns"],
                item["span_id"],
            ),
        )

        start_ns = min(
            span["start_ns"] for span in spans
        )

        end_ns = max(
            span["end_ns"] for span in spans
        )

        span_ids = {
            span["span_id"]
            for span in spans
        }

        for span in spans:
            span["offset_ms"] = round(
                (span["start_ns"] - start_ns)
                / 1_000_000,
                3,
            )

        missing_parents = sorted({
            span["parent_span_id"]
            for span in spans
            if span.get("parent_span_id")
            and span["parent_span_id"] not in span_ids
        })

        root_spans = [
            span["span_id"]
            for span in spans
            if not span.get("parent_span_id")
        ]

        children: dict[str, list[str]] = {}

        for span in spans:
            parent_id = span.get("parent_span_id")

            if parent_id:
                children.setdefault(
                    parent_id, [],
                ).append(span["span_id"])

        reachable: set[str] = set()
        pending = list(root_spans)

        while pending:
            span_id = pending.pop()

            if span_id in reachable:
                continue

            reachable.add(span_id)

            pending.extend(
                children.get(span_id, []),
            )

        hierarchy_connected = (
            bool(root_spans)
            and not missing_parents
            and reachable == span_ids
        )

        error_count = sum(
            span.get("status") == "ERROR"
            for span in spans
        )

        if remote_spans and local_spans:
            source = "merged"

        elif remote_spans:
            source = "jaeger"

        else:
            source = "memory"

        return {
            "trace_id": trace_id,
            "source": source,
            "jaeger_available": jaeger_available,
            "span_count": len(spans),
            "duration_ms": round(
                max(0, end_ns - start_ns)
                / 1_000_000,
                3,
            ),
            "start_ns": start_ns,
            "end_ns": end_ns,
            "status": (
                "ERROR" if error_count else "OK"
            ),
            "error_count": error_count,
            "root_span_ids": root_spans,
            "missing_parent_ids": missing_parents,
            "hierarchy_connected": hierarchy_connected,
            "spans": spans,
        }