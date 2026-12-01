from dataclasses import asdict

from fastapi import APIRouter, Depends

from app.core.security import Actor, require_role
from app.observability.alerts import Alert, evaluate_alerts
from app.observability.monitoring import (
    SystemHealthReport,
    check_system_health,
    get_runtime_stats,
)
from app.observability.tracing import get_current_trace_id, trace_span

router = APIRouter()


@router.get("/health", response_model=SystemHealthReport)
async def observability_health(
    actor: Actor = Depends(require_role("reviewer")),
):
    """Component health for API, MongoDB, Groq, and RAG."""
    return await check_system_health()


@router.get("/metrics")
async def observability_metrics(
    actor: Actor = Depends(require_role("reviewer")),
):
    """Live in-process metrics snapshot (counts, rates, and average LLM latency)."""
    stats = get_runtime_stats()
    return {
        "trace_id": get_current_trace_id(),
        **asdict(stats),
        "api_error_rate": round(stats.api_error_rate, 4),
        "llm_error_rate": round(stats.llm_error_rate, 4),
        "avg_llm_latency_ms": round(stats.avg_llm_latency_ms, 1),
        "agent_failure_rate": round(stats.agent_failure_rate, 4),
        "verification_failure_rate": round(stats.verification_failure_rate, 4),
        "low_retrieval_rate": round(stats.low_retrieval_rate, 4),
    }


@router.get("/alerts", response_model=list[Alert])
async def observability_alerts(
    actor: Actor = Depends(require_role("reviewer")),
):
    """Active threshold alerts evaluated against current runtime stats."""
    return evaluate_alerts(get_runtime_stats())


@router.get("/trace")
async def observability_trace(
    actor: Actor = Depends(require_role("reviewer")),
):
    """Return the active trace_id and emit a sample child span for Jaeger verification."""
    with trace_span("observability.trace_check", attributes={"check.source": "swagger"}):
        trace_id = get_current_trace_id()
    return {
        "trace_id": trace_id,
        "status": "ok" if trace_id else "inactive",
    }