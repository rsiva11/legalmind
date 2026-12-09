
"""Administrator-only system observability endpoints."""

from dataclasses import asdict

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Path,
    Query,
)

from app.config import get_settings
from app.core.roles import ADMIN
from app.core.security import Actor, require_role
from app.database.mongodb import get_database
from app.llm.model_config import calculate_cost_usd
from app.observability.alerts import (
    Alert,
    evaluate_alerts,
)
from app.observability.monitoring import (
    SystemHealthReport,
    check_system_health,
    get_runtime_stats,
)
from app.observability.opentelemetry import get_trace_buffer
from app.observability.tracing import (
    get_current_trace_id,
    trace_span,
)

router = APIRouter()


@router.get(
    "/health",
    response_model=SystemHealthReport,
)
async def observability_health(
    actor: Actor = Depends(require_role(ADMIN)),
):
    """Return API, MongoDB, Groq and RAG health."""

    return await check_system_health()


@router.get("/metrics")
async def observability_metrics(
    actor: Actor = Depends(require_role(ADMIN)),
):
    """Return the live runtime metrics snapshot."""

    stats = get_runtime_stats()

    return {
        "trace_id": get_current_trace_id(),
        **asdict(stats),
        "api_error_rate": round(
            stats.api_error_rate, 4
        ),
        "llm_error_rate": round(
            stats.llm_error_rate, 4
        ),
        "avg_llm_latency_ms": round(
            stats.avg_llm_latency_ms, 1
        ),
        "agent_failure_rate": round(
            stats.agent_failure_rate, 4
        ),
        "verification_failure_rate": round(
            stats.verification_failure_rate, 4
        ),
        "low_retrieval_rate": round(
            stats.low_retrieval_rate, 4
        ),
    }


@router.get("/costs")
async def observability_costs(
    actor: Actor = Depends(require_role(ADMIN)),
):
    """Return estimated LLM costs and token usage."""

    settings = get_settings()
    stats = get_runtime_stats()
    db = get_database()

    cost_by_agent: dict[str, float] = {}
    tokens_by_agent: dict[str, int] = {}
    recent_jobs: list[dict] = []

    hist_tokens = 0
    hist_calls = 0

    cursor = (
        db[settings.jobs_collection]
        .find(
            {"status": "completed"},
            {
                "_id": 1,
                "workflow": 1,
                "created_at": 1,
                "result.steps": 1,
            },
        )
        .sort("created_at", -1)
        .limit(50)
    )

    async for document in cursor:
        steps = (
            (document.get("result") or {})
            .get("steps")
            or []
        )

        job_tokens = 0
        job_calls = 0

        for step in steps:
            tokens = int(
                step.get("tokens") or 0
            )

            calls = int(
                step.get("llm_calls") or 0
            )

            agent = (
                step.get("agent")
                or "unknown"
            )

            job_tokens += tokens
            job_calls += calls

            tokens_by_agent[agent] = (
                tokens_by_agent.get(agent, 0)
                + tokens
            )

            prompt_tokens = int(tokens * 0.75)

            completion_tokens = max(
                0,
                tokens - prompt_tokens,
            )

            cost_by_agent[agent] = round(
                cost_by_agent.get(agent, 0.0)
                + calculate_cost_usd(
                    settings.groq_model,
                    prompt_tokens,
                    completion_tokens,
                ),
                6,
            )

        hist_tokens += job_tokens
        hist_calls += job_calls

        job_prompt = int(job_tokens * 0.75)

        job_completion = max(
            0,
            job_tokens - job_prompt,
        )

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

    total_tokens = max(
        hist_tokens,
        live_tokens,
    )

    estimated_prompt = (
        stats.total_prompt_tokens
        or int(total_tokens * 0.75)
    )

    estimated_completion = (
        stats.total_completion_tokens
        or max(
            0,
            total_tokens - estimated_prompt,
        )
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

    return {
        "trace_id": get_current_trace_id(),
        "model": settings.groq_model,
        "total_llm_calls": max(
            hist_calls,
            stats.llm_calls,
        ),
        "prompt_tokens": estimated_prompt,
        "completion_tokens": estimated_completion,
        "total_tokens": total_tokens,
        "estimated_cost_usd": round(
            total_cost, 6
        ),
        "cost_by_model_usd": (
            stats.cost_by_model
            or {
                settings.groq_model: round(
                    total_cost, 6
                ),
            }
        ),
        "cost_by_agent_usd": cost_by_agent,
        "tokens_by_agent": tokens_by_agent,
        "recent_jobs": recent_jobs[:10],
    }


@router.get(
    "/alerts",
    response_model=list[Alert],
)
async def observability_alerts(
    actor: Actor = Depends(require_role(ADMIN)),
):
    """Return active runtime threshold alerts."""

    return evaluate_alerts(
        get_runtime_stats()
    )


@router.get("/trace")
async def observability_trace(
    actor: Actor = Depends(require_role(ADMIN)),
):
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
        "status": (
            "ok"
            if trace_id
            else "inactive"
        ),
    }


@router.get("/traces")
async def list_recent_traces(
    limit: int = Query(
        30,
        ge=1,
        le=100,
    ),
    actor: Actor = Depends(require_role(ADMIN)),
):
    """List recent in-memory OpenTelemetry traces."""

    return get_trace_buffer().list_traces(
        limit
    )


@router.get("/traces/{trace_id}")
async def get_trace_waterfall(
    trace_id: str = Path(
        ...,
        pattern=r"^[a-f0-9]{32}$",
    ),
    actor: Actor = Depends(require_role(ADMIN)),
):
    """Retrieve the available spans for a trace ID."""

    spans = get_trace_buffer().get_trace(
        trace_id
    )

    if not spans:
        raise HTTPException(
            status_code=404,
            detail="Trace not found in recent buffer",
        )

    return {
        "trace_id": trace_id,
        "span_count": len(spans),
        "spans": spans,
    }
