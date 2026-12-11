
"""Adaptive output budgets for contract extraction stages."""

from dataclasses import dataclass
from types import MappingProxyType

from app.llm.token_manager import estimate_tokens


@dataclass(frozen=True, slots=True)
class StageBudget:
    minimum: int
    maximum: int
    context_ratio: float


_STAGE_BUDGETS = MappingProxyType(
    {
        "facts": StageBudget(
            minimum=1200,
            maximum=1800,
            context_ratio=0.45,
        ),
        "clauses": StageBudget(
            minimum=1800,
            maximum=2700,
            context_ratio=1.15,
        ),
        "obligations": StageBudget(
            minimum=1600,
            maximum=2400,
            context_ratio=1.05,
        ),
    }
)

_ROUNDING_UNIT = 100


def _round_up(value: int) -> int:
    return (
        (value + _ROUNDING_UNIT - 1)
        // _ROUNDING_UNIT
    ) * _ROUNDING_UNIT


def resolve_output_budget(
    stage: str,
    context_text: str,
) -> int:
    """Resolve a bounded initial output budget.

    Context size is used as a heuristic for extraction
    complexity. Existing request-wide token reservations
    and provider rate limits remain authoritative.
    """

    if stage not in _STAGE_BUDGETS:
        raise ValueError(
            f"Unsupported extraction stage: {stage}"
        )

    if not isinstance(context_text, str):
        raise TypeError(
            "Contract context must be a string"
        )

    policy = _STAGE_BUDGETS[stage]

    context_tokens = estimate_tokens(
        context_text
    )

    estimated_output = _round_up(
        int(context_tokens * policy.context_ratio)
    )

    return min(
        policy.maximum,
        max(
            policy.minimum,
            estimated_output,
        ),
    )


def resolve_contract_budgets(
    context_text: str,
) -> dict[str, int]:
    """Resolve initial budgets for all extraction stages."""

    return {
        stage: resolve_output_budget(
            stage,
            context_text,
        )
        for stage in _STAGE_BUDGETS
    }
