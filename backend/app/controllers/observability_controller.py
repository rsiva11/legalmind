
"""Administrator observability request controllers."""

from datetime import datetime
from typing import Any

from fastapi import HTTPException, Response

from app.core.security import Actor
from app.observability.alerts import Alert
from app.observability.monitoring import SystemHealthReport
from app.orchestration.orchestrator import Orchestrator
from app.schemas.performance import JobPerformanceReport
from app.services.monitoring_service import MonitoringService
from app.services.historical_observability import historical_job_snapshot
from app.services.observability_service import (
    ObservabilityError,
    ObservabilityService,
)
from app.services.performance_service import (
    PerformanceService,
)


class ObservabilityController:

    def __init__(
        self,
        monitoring: MonitoringService,
        observability: ObservabilityService,
        performance: PerformanceService | None = None,
    ) -> None:

        self._monitoring = monitoring

        self._observability = observability

        self._performance = (
            performance
            if performance is not None
            else PerformanceService()
        )

    @staticmethod
    def _protect(
        response: Response,
    ) -> None:

        response.headers["Cache-Control"] = "no-store"

    async def health(
        self,
        response: Response,
    ) -> SystemHealthReport:

        self._protect(response)

        return await self._monitoring.system_health()

    async def metrics(
        self,
        response: Response,
    ) -> dict[str, Any]:

        self._protect(response)

        return self._monitoring.metrics_snapshot(
            include_trace_id=True,
        )

    async def costs(
        self,
        response: Response,
        window: tuple[datetime, datetime] | None = None,
    ) -> dict[str, Any]:

        self._protect(response)

        return await self._observability.costs(**({"window": window} if window is not None else {}))

    async def alerts(
        self,
        response: Response,
    ) -> list[Alert]:

        self._protect(response)

        return self._monitoring.alerts()

    async def trace(
        self,
        response: Response,
    ) -> dict[str, Any]:

        self._protect(response)

        return self._observability.trace_check()

    async def list_traces(
        self,
        response: Response,
        limit: int,
        window: tuple[datetime, datetime] | None = None,
    ):

        self._protect(response)

        return self._observability.list_traces(
            limit, **({"window": window} if window is not None else {})
        )

    async def history_metrics(self, response: Response, window):
        self._protect(response)
        return await historical_job_snapshot(window)

    async def trace_history(self, response: Response, limit: int, window):
        self._protect(response)
        return await self._observability.trace_history(limit, window)

    async def trace_waterfall(
        self,
        response: Response,
        trace_id: str,
    ) -> dict[str, Any]:

        self._protect(response)

        try:

            return await self._observability.get_trace_waterfall(
                trace_id,
            )

        except ObservabilityError as exc:

            raise HTTPException(
                status_code=exc.status,
                detail=exc.message,
                headers={
                    "Cache-Control": "no-store",
                },
            ) from None

    async def job_performance(
        self,
        *,
        response: Response,
        job_id: str,
        actor: Actor,
        orchestrator: Orchestrator,
    ) -> JobPerformanceReport:
        """Return authorized job-performance diagnostics."""

        self._protect(response)

        job = await orchestrator.get_authorized_job(
            job_id,
            actor,
        )

        if job is None:

            raise HTTPException(
                status_code=404,
                detail="Job not found",
                headers={
                    "Cache-Control": "no-store",
                },
            )

        return self._performance.build_report(
            job
        )
