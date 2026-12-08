"""Model metadata and deterministic USD cost estimation for Groq models.

Rates are USD per 1,000,000 tokens (configurable estimates for cost analysis).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelPricing:
    model: str
    input_per_million_usd: float
    output_per_million_usd: float


# Configurable per-1M-token USD rates for supported Groq models
MODEL_PRICING: dict[str, ModelPricing] = {
    "openai/gpt-oss-120b": ModelPricing(
        model="openai/gpt-oss-120b",
        input_per_million_usd=0.15,
        output_per_million_usd=0.60,
    ),
    "llama-3.3-70b-versatile": ModelPricing(
        model="llama-3.3-70b-versatile",
        input_per_million_usd=0.59,
        output_per_million_usd=0.79,
    ),
    "llama-3.1-8b-instant": ModelPricing(
        model="llama-3.1-8b-instant",
        input_per_million_usd=0.05,
        output_per_million_usd=0.08,
    ),
}

DEFAULT_PRICING = ModelPricing(
    model="default",
    input_per_million_usd=0.20,
    output_per_million_usd=0.60,
)


def get_model_pricing(model: str) -> ModelPricing:
    return MODEL_PRICING.get(model, DEFAULT_PRICING)


def calculate_cost_usd(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
) -> float:
    """Deterministic cost calculation in USD (rounded to 6 decimals)."""
    pricing = get_model_pricing(model)
    input_cost = (max(0, prompt_tokens) / 1_000_000) * pricing.input_per_million_usd
    output_cost = (max(0, completion_tokens) / 1_000_000) * pricing.output_per_million_usd
    return round(input_cost + output_cost, 6)