"""Shared system health and runtime monitoring service."""

from dataclasses import asdict
from typing import Any

from app.config import get_settings
from app.database.mongodb import ping_database
from app.observability.alerts import (
    Alert,
    evaluate_alerts,
)
from app.observability.monitoring import (
    SystemHealthReport,
    check_system_health,
    get_runtime_stats,
)
from app.observability.tracing import get_current_trace_id
from app.observability.workload_metrics import workload_metrics_snapshot


class MonitoringService:
    """Coordinate system health and runtime metrics."""

    @staticmethod
    def metrics_snapshot(
        *,
        include_trace_id: bool = False,
        stats=None,
    ) -> dict[str, Any]:
        """Return a normalized runtime metrics snapshot."""

        if stats is None:
            stats = get_runtime_stats()

        snapshot = {
            **asdict(stats),
            "api_error_rate": round(
                stats.api_error_rate, 4,
            ),
            "llm_error_rate": round(
                stats.llm_error_rate, 4,
            ),
            "avg_llm_latency_ms": round(
                stats.avg_llm_latency_ms, 1,
            ),
            "agent_failure_rate": round(
                stats.agent_failure_rate, 4,
            ),
            "verification_failure_rate": round(
                stats.verification_failure_rate, 4,
            ),
            "low_retrieval_rate": round(
                stats.low_retrieval_rate, 4,
            ),
            **workload_metrics_snapshot(),
        }

        if include_trace_id:
            snapshot["trace_id"] = get_current_trace_id()

        return snapshot

    async def basic_health(self) -> dict[str, Any]:
        """Check application and database availability."""

        settings = get_settings()

        db_ok = await ping_database()

        return {
            "status": "ok" if db_ok else "degraded",
            "app": settings.app_name,
            "environment": settings.app_env,
            "database": "up" if db_ok else "down",
        }

    async def system_health(self) -> SystemHealthReport:
        """Retrieve detailed component health."""

        return await check_system_health()

    async def detailed_health(self) -> dict[str, Any]:
        """Retrieve health, metrics and threshold alerts."""

        report = await self.system_health()

        stats = get_runtime_stats()

        alerts = evaluate_alerts(stats)

        return {
            "health": report.model_dump(mode="json"),
            "metrics_snapshot": self.metrics_snapshot(
                stats=stats,
            ),
            "alerts": [
                alert.model_dump(mode="json")
                for alert in alerts
            ],
        }

    def alerts(self) -> list[Alert]:
        """Evaluate current runtime threshold alerts."""

        return evaluate_alerts(
            get_runtime_stats(),
        )