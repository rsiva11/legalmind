"""Administrator observability request and response controller."""

from typing import Any

from fastapi import HTTPException, Response

from app.observability.alerts import Alert
from app.observability.monitoring import SystemHealthReport
from app.services.monitoring_service import MonitoringService
from app.services.observability_service import (
    ObservabilityError,
    ObservabilityService,
)


class ObservabilityController:
    """Coordinate system observability API responses."""

    def __init__(
        self,
        monitoring: MonitoringService,
        observability: ObservabilityService,
    ) -> None:
        self._monitoring = monitoring
        self._observability = observability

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
    ) -> dict[str, Any]:
        self._protect(response)

        return await self._observability.costs()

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
    ):
        self._protect(response)

        return self._observability.list_traces(limit)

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