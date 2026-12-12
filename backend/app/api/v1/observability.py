"""Administrator-only system observability API routes."""

from fastapi import (
    APIRouter,
    Depends,
    Path,
    Query,
    Response,
)

from app.controllers.observability_controller import (
    ObservabilityController,
)
from app.core.roles import ADMIN
from app.core.security import Actor, require_role
from app.observability.alerts import Alert
from app.observability.monitoring import SystemHealthReport
from app.services.monitoring_service import MonitoringService
from app.services.observability_service import (
    ObservabilityService,
)


router = APIRouter()


def get_observability_controller() -> ObservabilityController:
    """Provide the observability controller."""

    return ObservabilityController(
        monitoring=MonitoringService(),
        observability=ObservabilityService(),
    )


@router.get(
    "/health",
    response_model=SystemHealthReport,
)
async def observability_health(
    response: Response,
    actor: Actor = Depends(require_role(ADMIN)),
    controller: ObservabilityController = Depends(
        get_observability_controller,
    ),
):
    """Return component health information."""

    return await controller.health(response)


@router.get("/metrics")
async def observability_metrics(
    response: Response,
    actor: Actor = Depends(require_role(ADMIN)),
    controller: ObservabilityController = Depends(
        get_observability_controller,
    ),
):
    """Return the current runtime metrics snapshot."""

    return await controller.metrics(response)


@router.get("/costs")
async def observability_costs(
    response: Response,
    actor: Actor = Depends(require_role(ADMIN)),
    controller: ObservabilityController = Depends(
        get_observability_controller,
    ),
):
    """Return estimated LLM costs and token consumption."""

    return await controller.costs(response)


@router.get(
    "/alerts",
    response_model=list[Alert],
)
async def observability_alerts(
    response: Response,
    actor: Actor = Depends(require_role(ADMIN)),
    controller: ObservabilityController = Depends(
        get_observability_controller,
    ),
):
    """Return current runtime threshold alerts."""

    return await controller.alerts(response)


@router.get("/trace")
async def observability_trace(
    response: Response,
    actor: Actor = Depends(require_role(ADMIN)),
    controller: ObservabilityController = Depends(
        get_observability_controller,
    ),
):
    """Emit a diagnostic tracing span."""

    return await controller.trace(response)


@router.get("/traces")
async def list_recent_traces(
    response: Response,
    limit: int = Query(
        30,
        ge=1,
        le=100,
    ),
    actor: Actor = Depends(require_role(ADMIN)),
    controller: ObservabilityController = Depends(
        get_observability_controller,
    ),
):
    """Return recent OpenTelemetry traces."""

    return await controller.list_traces(
        response,
        limit,
    )


@router.get("/traces/{trace_id}")
async def get_trace_waterfall(
    response: Response,
    trace_id: str = Path(
        ...,
        pattern=r"^[a-f0-9]{32}$",
    ),
    actor: Actor = Depends(require_role(ADMIN)),
    controller: ObservabilityController = Depends(
        get_observability_controller,
    ),
):
    """Retrieve a trace waterfall from available storage."""

    return await controller.trace_waterfall(
        response,
        trace_id,
    )