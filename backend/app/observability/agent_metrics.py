"""Per-agent OpenTelemetry metrics for LegalMind.

Security rule: Record only agent name, status, error_type, duration, and token
counts. Never attach agent inputs, outputs, prompts, or contract text.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from opentelemetry.metrics import Counter, Histogram

from app.observability.monitoring import get_runtime_stats
from app.observability.opentelemetry import get_meter

if TYPE_CHECKING:
    from app.agents.base_agent import AgentResult

_METER_NAME = "legalmind.agent_metrics"


@dataclass
class _AgentInstruments:
    executions: Counter
    failures: Counter
    duration_ms: Histogram
    llm_calls: Counter
    tokens: Counter


_instruments: _AgentInstruments | None = None


def _get_instruments() -> _AgentInstruments:
    """Lazily bind instruments to the active MeterProvider."""
    global _instruments
    if _instruments is not None:
        return _instruments

    meter = get_meter(_METER_NAME)
    _instruments = _AgentInstruments(
        executions=meter.create_counter(
            "legalmind.agent.executions",
            unit="1",
            description="Total agent executions by agent name and status.",
        ),
        failures=meter.create_counter(
            "legalmind.agent.failures",
            unit="1",
            description="Total failed agent executions by agent name and error type.",
        ),
        duration_ms=meter.create_histogram(
            "legalmind.agent.duration_ms",
            unit="ms",
            description="Agent execution duration in milliseconds.",
        ),
        llm_calls=meter.create_counter(
            "legalmind.agent.llm_calls",
            unit="1",
            description="Total LLM calls made by each agent.",
        ),
        tokens=meter.create_counter(
            "legalmind.agent.tokens",
            unit="1",
            description="Total tokens consumed by each agent (prompt vs completion).",
        ),
    )
    return _instruments


def reset_agent_metrics() -> None:
    """Clear cached instruments (useful in tests when swapping MeterProvider)."""
    global _instruments
    _instruments = None


def record_agent_execution(
    *,
    agent: str,
    status: str,
    duration_ms: int,
    llm_calls: int = 0,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    error_type: str | None = None,
) -> None:
    """Record metrics for a single agent run using safe metadata fields."""
    inst = _get_instruments()
    base_attrs = {"agent.name": agent, "agent.status": status}

    inst.executions.add(1, base_attrs)
    inst.duration_ms.record(max(0, duration_ms), base_attrs)

    stats = get_runtime_stats()
    stats.agent_runs += 1
    if status == "failed":
        stats.agent_failures += 1
        inst.failures.add(
            1,
            {"agent.name": agent, "error.type": error_type or "UnknownError"},
        )

    if llm_calls > 0:
        inst.llm_calls.add(llm_calls, {"agent.name": agent})
    if prompt_tokens > 0:
        inst.tokens.add(prompt_tokens, {"agent.name": agent, "token.type": "prompt"})
    if completion_tokens > 0:
        inst.tokens.add(completion_tokens, {"agent.name": agent, "token.type": "completion"})


def record_agent_result(result: AgentResult) -> None:
    """Convenience wrapper accepting an AgentResult from BaseAgent.run()."""
    record_agent_execution(
        agent=result.agent,
        status=result.status,
        duration_ms=result.duration_ms,
        llm_calls=result.usage.llm_calls,
        prompt_tokens=result.usage.prompt_tokens,
        completion_tokens=result.usage.completion_tokens,
        error_type=result.error_type,
    )