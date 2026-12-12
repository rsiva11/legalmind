"""System health HTTP response controller."""

from fastapi import status
from fastapi.responses import JSONResponse

from app.services.monitoring_service import MonitoringService


class HealthController:
    """Translate system health into HTTP responses."""

    def __init__(
        self,
        service: MonitoringService,
    ) -> None:
        self._service = service

    async def health(self) -> JSONResponse:
        """Return basic application availability."""

        body = await self._service.basic_health()

        status_code = (
            status.HTTP_200_OK
            if body["status"] == "ok"
            else status.HTTP_503_SERVICE_UNAVAILABLE
        )

        return JSONResponse(
            content=body,
            status_code=status_code,
            headers={"Cache-Control": "no-store"},
        )

    async def health_details(self) -> JSONResponse:
        """Return detailed system diagnostics."""

        body = await self._service.detailed_health()

        status_code = (
            status.HTTP_503_SERVICE_UNAVAILABLE
            if body["health"]["status"] == "unhealthy"
            else status.HTTP_200_OK
        )

        return JSONResponse(
            content=body,
            status_code=status_code,
            headers={"Cache-Control": "no-store"},
        )