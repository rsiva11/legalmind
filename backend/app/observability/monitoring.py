"""System health checks and lightweight runtime stats for LegalMind.

Security rule: Never include contract text, prompts, API keys, or PII in
health reports or runtime stats.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from app.config import get_settings
from app.database.mongodb import ping_database

HealthStatus = Literal["healthy", "degraded", "unhealthy"]


class ComponentHealth(BaseModel):
    status: HealthStatus
    latency_ms: float | None = None
    detail: str | None = None


class SystemHealthReport(BaseModel):
    status: HealthStatus
    app: str
    environment: str
    components: dict[str, ComponentHealth]


@dataclass
class RuntimeStats:
    """In-process counters used by alerts.py without needing external Prometheus."""

    api_requests: int = 0
    api_errors: int = 0
    llm_calls: int = 0
    llm_errors: int = 0
    llm_total_latency_ms: float = 0.0
    agent_runs: int = 0
    agent_failures: int = 0
    verification_runs: int = 0
    verification_failures: int = 0
    retrieval_calls: int = 0
    retrieval_low_scores: int = 0
    total_prompt_tokens: int = 0
    total_completion_tokens: int = 0
    total_estimated_cost_usd: float = 0.0
    cost_by_model: dict[str, float] = field(default_factory=dict)

    @property
    def api_error_rate(self) -> float:
        return self.api_errors / self.api_requests if self.api_requests else 0.0

    @property
    def llm_error_rate(self) -> float:
        return self.llm_errors / self.llm_calls if self.llm_calls else 0.0

    @property
    def avg_llm_latency_ms(self) -> float:
        return self.llm_total_latency_ms / self.llm_calls if self.llm_calls else 0.0

    @property
    def agent_failure_rate(self) -> float:
        return self.agent_failures / self.agent_runs if self.agent_runs else 0.0

    @property
    def verification_failure_rate(self) -> float:
        return self.verification_failures / self.verification_runs if self.verification_runs else 0.0

    @property
    def low_retrieval_rate(self) -> float:
        return self.retrieval_low_scores / self.retrieval_calls if self.retrieval_calls else 0.0


_stats = RuntimeStats()


def get_runtime_stats() -> RuntimeStats:
    return _stats


def reset_runtime_stats() -> None:
    global _stats
    _stats = RuntimeStats()


async def _check_mongodb() -> ComponentHealth:
    start = time.perf_counter()
    ok = await ping_database()
    latency_ms = round((time.perf_counter() - start) * 1000, 2)
    return ComponentHealth(
        status="healthy" if ok else "unhealthy",
        latency_ms=latency_ms,
        detail="ping ok" if ok else "ping failed",
    )


def _check_groq() -> ComponentHealth:
    from app.llm.groq_client import get_limiter

    settings = get_settings()
    if not settings.groq_api_key:
        return ComponentHealth(status="unhealthy", detail="GROQ_API_KEY missing")

    limiter = get_limiter()
    if limiter.limit > 0:
        used = limiter.used()
        ratio = used / limiter.limit
        if ratio >= 0.9:
            return ComponentHealth(
                status="degraded",
                detail=f"TPM budget high ({used}/{limiter.limit})",
            )
    return ComponentHealth(status="healthy", detail=f"model={settings.groq_model}")


def _check_rag() -> ComponentHealth:
    settings = get_settings()
    knowledge_exists = Path(settings.knowledge_dir).exists()
    has_model = bool(settings.embedding_model)
    if knowledge_exists and has_model:
        return ComponentHealth(status="healthy", detail=f"model={settings.embedding_model}")
    return ComponentHealth(
        status="degraded",
        detail="knowledge_dir or embedding_model unavailable",
    )


async def check_system_health() -> SystemHealthReport:
    """Check API, MongoDB, Groq, and RAG readiness without spending LLM tokens."""
    settings = get_settings()
    components = {
        "api": ComponentHealth(status="healthy", detail="responding"),
        "mongodb": await _check_mongodb(),
        "groq": _check_groq(),
        "rag": _check_rag(),
    }

    statuses = {c.status for c in components.values()}
    if "unhealthy" in statuses:
        overall: HealthStatus = "unhealthy"
    elif "degraded" in statuses:
        overall = "degraded"
    else:
        overall = "healthy"

    return SystemHealthReport(
        status=overall,
        app=settings.app_name,
        environment=settings.app_env,
        components=components,
    )