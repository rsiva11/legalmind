
"""Adaptive token budgets for grounded contract extraction."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType

from app.llm.token_manager import estimate_tokens


@dataclass(frozen=True, slots=True)
class StageBudget:
    """Initial output reservation policy."""

    minimum: int
    maximum: int
    context_ratio: float
    overhead: int


_STAGE_BUDGETS = MappingProxyType(
    {
        "facts": StageBudget(
            minimum=900,
            maximum=1800,
            context_ratio=0.45,
            overhead=200,
        ),
        "clauses": StageBudget(
            minimum=1400,
            maximum=3200,
            context_ratio=1.25,
            overhead=300,
        ),
        "obligations": StageBudget(
            minimum=1200,
            maximum=3600,
            context_ratio=1.40,
            overhead=300,
        ),
    }
)


_ROUNDING_UNIT = 100


def _round_up(value: int) -> int:
    """Round to the next token allocation unit."""

    return (
        (
            value
            + _ROUNDING_UNIT
            - 1
        )
        // _ROUNDING_UNIT
    ) * _ROUNDING_UNIT


def _validate_context(context_text: str) -> None:

    if not isinstance(context_text, str):
        raise TypeError(
            "Contract context must be a string"
        )


def _resolve_budget(
    policy: StageBudget,
    context_tokens: int,
) -> int:
    """Resolve an adaptive initial output reservation."""

    estimated_output = (
        int(
            context_tokens
            * policy.context_ratio
        )
        + policy.overhead
    )

    return min(
        policy.maximum,
        max(
            policy.minimum,
            _round_up(estimated_output),
        ),
    )


def resolve_output_budget(
    stage: str,
    context_text: str,
) -> int:
    """Calculate the initial output budget for one stage."""

    if stage not in _STAGE_BUDGETS:
        raise ValueError(
            f"Unsupported extraction stage: {stage}"
        )

    _validate_context(context_text)

    return _resolve_budget(
        _STAGE_BUDGETS[stage],
        estimate_tokens(context_text),
    )


def resolve_contract_budgets(
    context_text: str,
) -> dict[str, int]:
    """Calculate all extraction budgets using one estimate."""

    _validate_context(context_text)

    context_tokens = estimate_tokens(
        context_text
    )

    return {
        stage: _resolve_budget(
            policy,
            context_tokens,
        )
        for stage, policy in _STAGE_BUDGETS.items()
    }
