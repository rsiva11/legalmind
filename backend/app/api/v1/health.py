"""System health API route definitions."""

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.controllers.health_controller import HealthController
from app.services.monitoring_service import MonitoringService


router = APIRouter(tags=["system"])


def get_health_controller() -> HealthController:
    """Provide the system health controller."""

    return HealthController(
        MonitoringService(),
    )


@router.get("/health")
async def health(
    controller: HealthController = Depends(
        get_health_controller,
    ),
) -> JSONResponse:
    """Return application and database availability."""

    return await controller.health()


@router.get("/health/details")
async def health_details(
    controller: HealthController = Depends(
        get_health_controller,
    ),
) -> JSONResponse:
    """Return detailed system health diagnostics."""

    return await controller.health_details()