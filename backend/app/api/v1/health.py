from dataclasses import asdict

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.database.mongodb import ping_database
from app.observability.alerts import evaluate_alerts
from app.observability.monitoring import check_system_health, get_runtime_stats

router = APIRouter(tags=["system"])


@router.get("/health")
async def health() -> JSONResponse:
    settings = get_settings()
    db_ok = await ping_database()
    body = {
        "status": "ok" if db_ok else "degraded",
        "app": settings.app_name,
        "environment": settings.app_env,
        "database": "up" if db_ok else "down",
    }
    return JSONResponse(body, status_code=200 if db_ok else 503)


@router.get("/health/details")
async def health_details() -> JSONResponse:
    report = await check_system_health()
    stats = get_runtime_stats()
    alerts = evaluate_alerts(stats)
    body = {
        "health": report.model_dump(),
        "metrics_snapshot": {
            **asdict(stats),
            "api_error_rate": round(stats.api_error_rate, 4),
            "llm_error_rate": round(stats.llm_error_rate, 4),
            "avg_llm_latency_ms": round(stats.avg_llm_latency_ms, 1),
            "agent_failure_rate": round(stats.agent_failure_rate, 4),
            "verification_failure_rate": round(stats.verification_failure_rate, 4),
            "low_retrieval_rate": round(stats.low_retrieval_rate, 4),
        },
        "alerts": [a.model_dump() for a in alerts],
    }
    status_code = 200 if report.status != "unhealthy" else 503
    return JSONResponse(body, status_code=status_code)