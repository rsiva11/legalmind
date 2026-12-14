
"""Administrator-only observability API routes."""

from datetime import datetime

from app.utils.date_window import get_date_window
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Path,
    Query,
    Response,
)

from app.controllers.observability_controller import (
    ObservabilityController,
)
from app.core.roles import ADMIN
from app.core.security import Actor, require_role
from app.dependencies import get_orchestrator
from app.observability.alerts import Alert
from app.observability.monitoring import SystemHealthReport
from app.orchestration.orchestrator import Orchestrator
from app.schemas.performance import JobPerformanceReport
from app.services.monitoring_service import MonitoringService
from app.services.observability_service import (
    ObservabilityService,
)
from app.services.performance_service import (
    PerformanceService,
)


router = APIRouter()


def get_observability_controller() -> ObservabilityController:

    return ObservabilityController(
        monitoring=MonitoringService(),
        observability=ObservabilityService(),
        performance=PerformanceService(),
    )


@router.get(
    "/health",
    response_model=SystemHealthReport,
)
async def observability_health(
    response: Response,
    actor: Actor = Depends(
        require_role(ADMIN)
    ),
    controller: ObservabilityController = Depends(
        get_observability_controller
    ),
):

    return await controller.health(
        response
    )


@router.get("/metrics")
async def observability_metrics(
    response: Response,
    actor: Actor = Depends(
        require_role(ADMIN)
    ),
    controller: ObservabilityController = Depends(
        get_observability_controller
    ),
):

    return await controller.metrics(
        response
    )


@router.get("/costs")
async def observability_costs(
    response: Response,
    window: tuple[datetime, datetime] | None = Depends(get_date_window),
    actor: Actor = Depends(
        require_role(ADMIN)
    ),
    controller: ObservabilityController = Depends(
        get_observability_controller
    ),
):

    return await controller.costs(response, window=window)


@router.get(
    "/alerts",
    response_model=list[Alert],
)
async def observability_alerts(
    response: Response,
    actor: Actor = Depends(
        require_role(ADMIN)
    ),
    controller: ObservabilityController = Depends(
        get_observability_controller
    ),
):

    return await controller.alerts(
        response
    )


@router.get("/trace")
async def observability_trace(
    response: Response,
    actor: Actor = Depends(
        require_role(ADMIN)
    ),
    controller: ObservabilityController = Depends(
        get_observability_controller
    ),
):

    return await controller.trace(
        response
    )


@router.get("/traces")
async def list_recent_traces(
    response: Response,
    window: tuple[datetime, datetime] | None = Depends(get_date_window),
    limit: int = Query(
        30,
        ge=1,
        le=100,
    ),
    actor: Actor = Depends(
        require_role(ADMIN)
    ),
    controller: ObservabilityController = Depends(
        get_observability_controller
    ),
):

    return await controller.list_traces(
        response,
        limit,
        window=window,
    )


@router.get("/history/metrics")
async def historical_metrics(
    response: Response,
    window: tuple[datetime, datetime] | None = Depends(get_date_window),
    actor: Actor = Depends(require_role(ADMIN)),
    controller: ObservabilityController = Depends(get_observability_controller),
):
    if window is None:
        raise HTTPException(422, "A start and end window are required.")
    return await controller.history_metrics(response, window)


@router.get("/history/traces")
async def historical_traces(
    response: Response,
    window: tuple[datetime, datetime] | None = Depends(get_date_window),
    limit: int = Query(30, ge=1, le=100),
    actor: Actor = Depends(require_role(ADMIN)),
    controller: ObservabilityController = Depends(get_observability_controller),
):
    if window is None:
        raise HTTPException(422, "A start and end window are required.")
    return await controller.trace_history(response, limit, window)


@router.get("/traces/{trace_id}")
async def get_trace_waterfall(
    response: Response,
    trace_id: str = Path(
        ...,
        pattern=r"^[a-f0-9]{32}$",
    ),
    actor: Actor = Depends(
        require_role(ADMIN)
    ),
    controller: ObservabilityController = Depends(
        get_observability_controller
    ),
):

    return await controller.trace_waterfall(
        response,
        trace_id,
    )


@router.get(
    "/performance/jobs/{job_id}",
    response_model=JobPerformanceReport,
)
async def get_job_performance(
    response: Response,
    job_id: str = Path(
        ...,
        pattern=r"^[a-f0-9]{32}$",
    ),
    actor: Actor = Depends(
        require_role(ADMIN)
    ),
    orchestrator: Orchestrator = Depends(
        get_orchestrator
    ),
    controller: ObservabilityController = Depends(
        get_observability_controller
    ),
) -> JobPerformanceReport:
    """Retrieve job-level performance diagnostics."""

    return await controller.job_performance(
        response=response,
        job_id=job_id,
        actor=actor,
        orchestrator=orchestrator,
    )
