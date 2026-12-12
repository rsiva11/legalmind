
"""Validated structured LLM generation with bounded recovery."""

from __future__ import annotations

import json
import logging
import re
import time

from functools import lru_cache
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from app.config import get_settings
from app.llm.groq_client import (
    chat,
    get_limiter,
)
from app.llm.token_manager import (
    estimate_tokens,
    get_tracker,
)


logger = logging.getLogger(__name__)


T = TypeVar(
    "T",
    bound=BaseModel,
)


_MAX_REPORTED_ERRORS = 8

_MAX_RETRY_REPLY_CHARS = 1500

_OUTPUT_GROWTH_FACTOR = 1.5

_OUTPUT_MAX_ATTEMPTS = 3


_FENCE_PATTERN = re.compile(
    r"^```(?:json)?\s*|\s*```$",
    flags=re.IGNORECASE,
)


_SAFE_LOCATION_PATTERN = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_]{0,63}$"
)


_SCHEMA_MAP_FIELDS = frozenset(
    {
        "$defs",
        "definitions",
        "properties",
        "patternProperties",
        "dependentSchemas",
    }
)


_SCHEMA_CHILD_FIELDS = frozenset(
    {
        "items",
        "additionalProperties",
        "unevaluatedProperties",
        "unevaluatedItems",
        "contains",
        "not",
        "if",
        "then",
        "else",
        "propertyNames",
        "contentSchema",
    }
)


_SCHEMA_LIST_FIELDS = frozenset(
    {
        "anyOf",
        "allOf",
        "oneOf",
        "prefixItems",
    }
)


class StructuredOutputError(Exception):
    """The model failed to generate valid structured output."""


class OutputTruncated(StructuredOutputError):
    """The model exhausted its output-token allocation."""


def _elapsed_ms(
    started: float,
) -> int:

    return max(
        0,
        int(
            (
                time.perf_counter()
                - started
            ) * 1000
        ),
    )


def _reject_duplicate_keys(
    pairs: list[tuple[str, object]],
) -> dict:
    """Reject ambiguous duplicate JSON object keys."""

    result = {}

    for key, value in pairs:

        if key in result:

            raise ValueError(
                "Duplicate JSON object key"
            )

        result[key] = value

    return result


def _reject_nonfinite(
    value: str,
):
    """Reject non-standard JSON numeric constants."""

    raise ValueError(
        "Non-finite JSON numeric constant"
    )


def _extract_json(
    text: str,
) -> dict:
    """Parse a complete JSON object without fabricating content."""

    if not isinstance(text, str):

        raise ValueError(
            "Expected a textual JSON response"
        )

    cleaned = _FENCE_PATTERN.sub(
        "",
        text.strip(),
    ).strip()

    start = cleaned.find("{")

    end = cleaned.rfind("}")

    if start < 0 or end <= start:

        raise ValueError(
            "No JSON object found in the reply"
        )

    payload = json.loads(
        cleaned[start:end + 1],
        object_pairs_hook=_reject_duplicate_keys,
        parse_constant=_reject_nonfinite,
    )

    if not isinstance(payload, dict):

        raise ValueError(
            "Expected a JSON object"
        )

    return payload


def _compact_schema(
    node,
):
    """Remove redundant schema titles.

    Preserve descriptions, defaults, property names,
    references, enums and validation constraints.
    """

    if not isinstance(node, dict):

        return node

    result = {}

    for key, value in node.items():

        if key == "title":

            continue

        if (
            key in _SCHEMA_MAP_FIELDS
            and isinstance(value, dict)
        ):

            result[key] = {
                name: _compact_schema(child)
                for name, child in value.items()
            }

        elif key in _SCHEMA_CHILD_FIELDS:

            if isinstance(value, list):

                result[key] = [
                    _compact_schema(child)
                    for child in value
                ]

            else:

                result[key] = _compact_schema(
                    value
                )

        elif (
            key in _SCHEMA_LIST_FIELDS
            and isinstance(value, list)
        ):

            result[key] = [
                _compact_schema(child)
                for child in value
            ]

        else:

            result[key] = value

    return result


@lru_cache(maxsize=128)
def _schema_json(
    schema: type[BaseModel],
) -> str:
    """Cache compact schema definitions by Pydantic model."""

    compact = _compact_schema(
        schema.model_json_schema()
    )

    return json.dumps(
        compact,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def _with_schema_instruction(
    messages: list[dict[str, str]],
    schema: type[BaseModel],
) -> list[dict[str, str]]:
    """Attach output constraints without mutating messages."""

    instruction = (
        "Return one complete JSON object matching "
        "the following schema. All constraints are "
        "mandatory. Use compact JSON without markdown "
        "or unnecessary formatting.\n"
        + _schema_json(schema)
    )

    output = [
        dict(message)
        for message in messages
    ]

    if (
        output
        and output[0]["role"] == "system"
    ):

        output[0]["content"] += (
            "\n\n"
            + instruction
        )

    else:

        output.insert(
            0,
            {
                "role": "system",
                "content": instruction,
            },
        )

    return output


def _validation_errors(
    exc: Exception,
) -> list[dict]:
    """Extract bounded validation metadata."""

    if not isinstance(
        exc,
        ValidationError,
    ):

        return []

    return exc.errors(
        include_input=False,
        include_context=True,
        include_url=False,
    )[:_MAX_REPORTED_ERRORS]


def _safe_location(
    location: tuple,
) -> str:
    """Sanitize validation paths used in correction prompts."""

    parts = []

    for part in location:

        if isinstance(part, int):

            parts.append(
                str(part)
            )

        elif (
            isinstance(part, str)
            and _SAFE_LOCATION_PATTERN.fullmatch(
                part
            )
        ):

            parts.append(part)

        else:

            parts.append(
                "<field>"
            )

    return (
        ".".join(parts)
        or "<root>"
    )


def _error_locations(
    exc: Exception,
) -> str:

    errors = _validation_errors(
        exc
    )

    if not errors:

        return ""

    parts = [
        (
            f"{_safe_location(error['loc'])}:"
            f"{error['type']}"
        )
        for error in errors
    ]

    return (
        " | errors="
        + ", ".join(parts)
    )


def _correction_instruction(
    exc: Exception,
) -> str:
    """Generate concise schema-specific correction instructions."""

    if not isinstance(
        exc,
        ValidationError,
    ):

        return (
            "The previous reply contained invalid JSON. "
            "Return one complete schema-valid JSON object. "
            "Preserve all material supported information."
        )

    corrections = []

    for error in _validation_errors(exc):

        location = _safe_location(
            error["loc"]
        )

        error_type = error["type"]

        context = error.get("ctx") or {}

        if error_type in {
            "string_too_long",
            "string_too_short",
            "too_long",
            "too_short",
        }:

            is_maximum = error_type in {
                "string_too_long",
                "too_long",
            }

            constraint = (
                "maximum"
                if is_maximum
                else "minimum"
            )

            limit = context.get(
                "max_length"
                if is_maximum
                else "min_length"
            )

            unit = (
                "characters"
                if error_type.startswith("string")
                else "items"
            )

            if isinstance(limit, int):

                instruction = (
                    f"{constraint} "
                    f"{limit} {unit}"
                )

            else:

                instruction = (
                    f"respect the {constraint} "
                    "schema length"
                )

        elif error_type == "missing":

            instruction = (
                "required field is missing"
            )

        elif error_type == "literal_error":

            instruction = (
                "use an allowed schema value"
            )

        else:

            instruction = (
                f"correct {error_type}"
            )

        corrections.append(
            f"{location}: {instruction}."
        )

    return (
        "Correct the following schema errors:\n"
        + "\n".join(corrections)
        + "\nPreserve supported information and "
        "return one complete JSON object."
    )


def _contract_constraints(
    schema: type[BaseModel],
) -> str:
    """Align retry instructions with contract evidence schemas."""

    if not schema.__module__.startswith(
        "app.agents.contract."
    ):

        return ""

    # Local import avoids introducing an unnecessary
    # dependency during module initialization.
    from app.agents.contract.schemas import (
        MIN_QUOTE_LENGTH,
        TARGET_QUOTE_LENGTH,
        MAX_QUOTE_LENGTH,
        MAX_EVIDENCE_REFS,
    )

    return (
        " Evidence quotations must be exact contiguous "
        "passages from their referenced evidence. "
        f"Use {MIN_QUOTE_LENGTH}-{MAX_QUOTE_LENGTH} "
        "characters per quotation. "
        f"Normally remain within {TARGET_QUOTE_LENGTH} "
        "characters, but preserve longer quotations "
        "when necessary for complete support. "
        f"Use no more than {MAX_EVIDENCE_REFS} "
        "references per finding. "
        "Never fabricate, paraphrase or silently "
        "truncate supporting quotations."
    )


def _estimate_prompt_tokens(
    messages: list[dict[str, str]],
) -> int:
    """Match the provider client's reservation estimator."""

    return sum(
        estimate_tokens(
            message["content"]
        ) + 4
        for message in messages
    )


def _available_output_capacity(
    messages: list[dict[str, str]],
) -> int | None:
    """Resolve output capacity from active token constraints.

    This is a preflight estimate, not a reservation.

    The request-wide token manager and provider limiter
    remain authoritative during actual execution.
    """

    estimated_prompt = _estimate_prompt_tokens(
        messages
    )

    capacities: list[int] = []

    tracker = get_tracker()

    if tracker is not None:

        capacities.append(
            tracker.remaining_tokens
            - estimated_prompt
        )

    limiter = get_limiter()

    if limiter.limit > 0:

        capacities.append(
            limiter.limit
            - estimated_prompt
        )

    if not capacities:

        return None

    return max(
        0,
        min(capacities),
    )


def _resolve_output_limit(
    chat_kwargs: dict,
) -> int:
    """Resolve explicit or configured output-token limits."""

    current = chat_kwargs.get(
        "max_tokens"
    )

    if current is None:

        current = get_settings().llm_max_tokens

    if (
        isinstance(current, bool)
        or not isinstance(current, int)
        or current <= 0
    ):

        raise ValueError(
            "Output token limit must be a "
            "positive integer"
        )

    return current


def _increase_output_limit(
    chat_kwargs: dict,
    messages: list[dict[str, str]] | None = None,
) -> dict:
    """Increase a truncated output budget within safe capacity."""

    current = _resolve_output_limit(
        chat_kwargs
    )

    desired = max(
        current + 1,
        int(
            current
            * _OUTPUT_GROWTH_FACTOR
        ),
    )

    capacity = (
        _available_output_capacity(
            messages
        )
        if messages is not None
        else None
    )

    next_limit = (
        min(
            desired,
            capacity,
        )
        if capacity is not None
        else desired
    )

    if next_limit <= current:

        logger.warning(
            "Structured-output expansion unavailable: "
            "current_limit=%d available_capacity=%s",
            current,
            capacity,
        )

        raise OutputTruncated(
            "Insufficient token capacity "
            "for truncation recovery"
        ) from None

    logger.info(
        "Structured-output budget expanded: "
        "previous_limit=%d next_limit=%d",
        current,
        next_limit,
    )

    return {
        **chat_kwargs,
        "max_tokens": next_limit,
    }


def _build_truncation_retry(
    base_convo: list[dict[str, str]],
    contract_rules: str,
) -> list[dict[str, str]]:
    """Regenerate without including incomplete model JSON."""

    return [
        *base_convo,
        {
            "role": "user",
            "content": (
                "The previous response was truncated. "
                "Return one complete JSON object. "
                "Use concise values and compact JSON. "
                "Preserve material findings, conditions, "
                "exceptions and supporting evidence."
                + contract_rules
            ),
        },
    ]


def _build_correction_retry(
    *,
    base_convo: list[dict[str, str]],
    previous_reply: str,
    correction: str,
) -> list[dict[str, str]]:
    """Include previous output only when useful and bounded."""

    if (
        0 < len(previous_reply)
        <= _MAX_RETRY_REPLY_CHARS
    ):

        return [
            *base_convo,
            {
                "role": "assistant",
                "content": previous_reply,
            },
            {
                "role": "user",
                "content": correction,
            },
        ]

    return [
        *base_convo,
        {
            "role": "user",
            "content": correction,
        },
    ]


async def chat_structured(
    messages: list[dict[str, str]],
    schema: type[T],
    *,
    max_attempts: int = 2,
    **chat_kwargs,
) -> T:
    """Generate and validate complete structured LLM output.

    Guarantees:
    - Returned objects pass Pydantic validation.
    - Truncated and filtered replies are rejected.
    - Correction attempts are explicitly bounded.
    - Output expansion respects estimated token capacity.
    - Provider and request-budget failures propagate.
    - Cancellation is never suppressed.
    - Caller messages are not mutated.
    """

    if (
        isinstance(max_attempts, bool)
        or not isinstance(max_attempts, int)
        or not 1 <= max_attempts <= _OUTPUT_MAX_ATTEMPTS
    ):

        raise ValueError(
            "max_attempts must be an integer "
            f"between 1 and {_OUTPUT_MAX_ATTEMPTS}"
        )

    started = time.perf_counter()

    base_convo = _with_schema_instruction(
        messages,
        schema,
    )

    convo = base_convo

    contract_rules = _contract_constraints(
        schema
    )

    request_kwargs = dict(
        chat_kwargs
    )

    total_prompt_tokens = 0

    total_completion_tokens = 0

    total_waited_ms = 0

    total_inference_ms = 0

    for attempt in range(
        1,
        max_attempts + 1,
    ):

        result = await chat(
            convo,
            **request_kwargs,
        )

        total_prompt_tokens += (
            result.prompt_tokens
        )

        total_completion_tokens += (
            result.completion_tokens
        )

        total_waited_ms += (
            result.waited_ms
        )

        total_inference_ms += (
            result.latency_ms
        )

        if result.finish_reason == "content_filter":

            logger.warning(
                "Structured-output response filtered: "
                "schema=%s attempt=%d",
                schema.__name__,
                attempt,
            )

            raise StructuredOutputError(
                "Provider filtered structured output"
            )

        if result.finish_reason == "length":

            logger.warning(
                "Structured-output truncation: "
                "schema=%s attempt=%d/%d "
                "completion_tokens=%d output_limit=%s",
                schema.__name__,
                attempt,
                max_attempts,
                result.completion_tokens,
                request_kwargs.get("max_tokens"),
            )

            if attempt >= max_attempts:

                raise OutputTruncated(
                    "Output token limit exhausted"
                ) from None

            convo = _build_truncation_retry(
                base_convo,
                contract_rules,
            )

            request_kwargs = (
                _increase_output_limit(
                    request_kwargs,
                    convo,
                )
            )

            continue

        if result.finish_reason in {
            "tool_calls",
            "function_call",
        }:

            raise StructuredOutputError(
                "Unexpected tool-call response "
                "during structured generation"
            )

        try:

            payload = _extract_json(
                result.text
            )

            validated = schema.model_validate(
                payload
            )

        except ValueError as exc:

            logger.warning(
                "Structured-output validation failed: "
                "schema=%s attempt=%d/%d "
                "error_type=%s reply_chars=%d "
                "finish_reason=%s completion_tokens=%d%s",
                schema.__name__,
                attempt,
                max_attempts,
                type(exc).__name__,
                len(result.text),
                result.finish_reason,
                result.completion_tokens,
                _error_locations(exc),
            )

            if attempt >= max_attempts:

                raise StructuredOutputError(
                    f"No valid {schema.__name__} output "
                    f"after {max_attempts} attempts"
                ) from None

            correction = (
                _correction_instruction(exc)
                + contract_rules
            )

            convo = _build_correction_retry(
                base_convo=base_convo,
                previous_reply=result.text,
                correction=correction,
            )

            # If including previous output would cause
            # the next call to exceed estimated capacity,
            # remove it and retain only the correction.
            capacity = _available_output_capacity(
                convo
            )

            output_limit = _resolve_output_limit(
                request_kwargs
            )

            if (
                capacity is not None
                and capacity < output_limit
            ):

                convo = [
                    *base_convo,
                    {
                        "role": "user",
                        "content": correction,
                    },
                ]

            continue

        logger.info(
            "Structured-output completed: "
            "schema=%s attempts=%d "
            "prompt_tokens=%d completion_tokens=%d "
            "inference_ms=%d limiter_waited_ms=%d "
            "total_duration_ms=%d",
            schema.__name__,
            attempt,
            total_prompt_tokens,
            total_completion_tokens,
            total_inference_ms,
            total_waited_ms,
            _elapsed_ms(started),
        )

        return validated

    raise StructuredOutputError(
        f"No valid output after "
        f"{max_attempts} attempts"
    )
