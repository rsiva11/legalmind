
"""Validated structured LLM generation with bounded recovery."""

from __future__ import annotations

import json
import logging
import re
import time

from functools import lru_cache
from typing import TypeVar, get_args

from pydantic import BaseModel, ValidationError

from app.config import get_settings
from app.llm.groq_client import (
    chat,
    get_limiter,
    response_format_token_reservation,
)
from app.llm.native_contract_schema import contract_response_format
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

# Retain compatibility with existing imports.
OUTPUT_MAX_ATTEMPTS = _OUTPUT_MAX_ATTEMPTS


_FENCE_PATTERN = re.compile(
    r"^```(?:json)?\s*|\s*```$",
    flags=re.IGNORECASE,
)


_SAFE_LOCATION_PATTERN = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_]{0,63}$"
)


_SCHEMA_MAP_FIELDS = frozenset({
    "$defs",
    "definitions",
    "properties",
    "patternProperties",
    "dependentSchemas",
})


_SCHEMA_CHILD_FIELDS = frozenset({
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
})


_SCHEMA_LIST_FIELDS = frozenset({
    "anyOf",
    "allOf",
    "oneOf",
    "prefixItems",
})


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
    """Parse complete JSON without fabricating content."""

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
    """Cache compact schema definitions by model identity."""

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
    """Attach output constraints without mutating input messages."""

    instruction = (
        "Return one complete JSON object matching "
        "the following schema. All constraints are mandatory. "
        "Use compact JSON without markdown or unnecessary formatting. "
        "Before returning the object, verify all enum values, "
        "required fields, string lengths and array lengths.\n"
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
    """Extract bounded validation diagnostics."""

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
    """Sanitize validation paths used in logs and prompts."""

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
    """Return sanitized validation-error locations."""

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


@lru_cache(maxsize=1)
def _allowed_clause_types_json() -> str:
    """Resolve permitted categories from the contract schema."""

    from app.agents.contract.schemas import ClauseType

    return json.dumps(
        list(get_args(ClauseType)),
        separators=(",", ":"),
    )


def _correction_instruction(
    exc: Exception,
    schema: type[BaseModel] | None = None,
) -> str:
    """Generate explicit schema-specific recovery instructions.

    Validation errors are never repaired by silently truncating
    contractual statements, changing evidence quotations or
    assigning arbitrary clause categories.
    """

    if not isinstance(
        exc,
        ValidationError,
    ):

        return (
            "The previous reply contained invalid JSON. "
            "Return exactly one complete schema-valid JSON object. "
            "Use valid JSON syntax and compact formatting. "
            "Preserve all materially supported information. "
            "Recheck every field against the supplied schema."
        )

    is_contract_schema = bool(
        schema is not None
        and schema.__module__.startswith(
            "app.agents.contract."
        )
    )

    corrections: list[str] = []

    for error in _validation_errors(exc):

        location_parts = error["loc"]

        location = _safe_location(
            location_parts
        )

        error_type = error["type"]

        context = error.get("ctx") or {}

        field_name = (
            location_parts[-1]
            if location_parts
            else None
        )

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
                    f"respect the {constraint} "
                    f"of {limit} {unit}"
                )

            else:

                instruction = (
                    f"respect the {constraint} "
                    "schema length"
                )

            if (
                is_contract_schema
                and error_type == "string_too_long"
                and field_name == "summary"
            ):

                instruction += (
                    ". Rewrite the clause summary concisely "
                    "while preserving its material contractual "
                    "effect, conditions, exceptions and limits. "
                    "Do not mechanically truncate the statement"
                )

            elif (
                is_contract_schema
                and field_name == "quote"
            ):

                instruction += (
                    ". Select an exact contiguous passage "
                    "from the original evidence that satisfies "
                    "the length constraint. Never paraphrase "
                    "or reconstruct the quotation"
                )

        elif error_type == "missing":

            instruction = (
                "required field is missing. Supply a supported "
                "value or use null only where permitted"
            )

        elif error_type == "literal_error":

            if (
                is_contract_schema
                and field_name == "clause_type"
            ):

                instruction = (
                    "use exactly one of these permitted "
                    f"clause types: {_allowed_clause_types_json()}. "
                    "Do not invent or rename categories. "
                    "Choose a category only when the supplied "
                    "evidence genuinely supports it"
                )

            else:

                expected = context.get(
                    "expected"
                )

                if (
                    isinstance(expected, str)
                    and 0 < len(expected) <= 500
                ):

                    instruction = (
                        f"use exactly one permitted value: "
                        f"{expected}"
                    )

                else:

                    instruction = (
                        "use an exact value permitted "
                        "by the schema"
                    )

        elif error_type == "string_pattern_mismatch":

            if (
                is_contract_schema
                and field_name == "label"
            ):

                instruction = (
                    "use an exact evidence label from the "
                    "supplied document, such as E1. "
                    "Do not invent or renumber evidence labels"
                )

            else:

                instruction = (
                    "use a value matching the schema pattern"
                )

        elif error_type in {
            "list_type",
            "dict_type",
            "model_type",
            "string_type",
            "int_type",
            "float_type",
            "bool_type",
        }:

            instruction = (
                "use the exact JSON data type "
                "required by the schema"
            )

        else:

            instruction = (
                f"correct the schema violation: {error_type}"
            )

        corrections.append(
            f"{location}: {instruction}."
        )

    contract_instruction = (
        "Do not invent clause categories or modify "
        "evidence quotations. "
        if is_contract_schema
        else ""
    )

    return (
        "The previous response failed schema validation.\n"
        "Regenerate one complete JSON object.\n"
        "Correct every constraint violation below:\n"
        + "\n".join(corrections)
        + "\nRecheck all fields against the original schema, "
        "not only the reported invalid fields. "
        "Preserve all materially supported findings. "
        + contract_instruction
        + "Do not introduce new schema violations. "
        "Return only the complete valid JSON object."
    )


def _contract_constraints(
    schema: type[BaseModel],
) -> str:
    """Align retry instructions with contract evidence schemas."""

    if not schema.__module__.startswith(
        "app.agents.contract."
    ):

        return ""

    from app.agents.contract.schemas import (
        MIN_QUOTE_LENGTH,
        TARGET_QUOTE_LENGTH,
        MAX_QUOTE_LENGTH,
        MAX_EVIDENCE_REFS,
    )

    constraints = (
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

    # Apply clause-specific constraints only to schemas
    # that contain the clauses field.
    if "clauses" in schema.model_fields:

        constraints += (
            " Return at most 20 clauses. "
            "Each clause summary must be at most "
            "500 characters. Prefer 100-250 characters "
            "when sufficient to preserve material meaning. "
            "Every clause_type must be one of: "
            + _allowed_clause_types_json()
            + ". Never invent or rename categories. "
            "Recheck every clause summary and category "
            "before returning the JSON object."
        )

    return constraints


def _estimate_prompt_tokens(
    messages: list[dict[str, str]],
) -> int:
    """Match the Groq client's reservation estimator."""

    return sum(
        estimate_tokens(
            message["content"]
        ) + 4
        for message in messages
    )


def _available_output_capacity(
    messages: list[dict[str, str]],
    response_format: dict | None = None,
) -> int | None:
    """Resolve estimated output capacity from active constraints.

    This is a preflight estimate, not a reservation.
    Actual admission remains controlled by the request
    token manager and provider rate limiter.
    """

    estimated_prompt = _estimate_prompt_tokens(
        messages
    ) + response_format_token_reservation(response_format)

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

        current = (
            get_settings()
            .llm_max_tokens
        )

    if (
        isinstance(current, bool)
        or not isinstance(current, int)
        or current <= 0
    ):

        raise ValueError(
            "Output token limit must be "
            "a positive integer"
        )

    return current


def _increase_output_limit(
    chat_kwargs: dict,
    messages: list[dict[str, str]] | None = None,
) -> dict:
    """Increase a truncated output allocation safely."""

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
        _available_output_capacity(messages, chat_kwargs["response_format"])
        if chat_kwargs.get("response_format") is not None and messages is not None
        else _available_output_capacity(messages)
        if messages is not None
        else None
    )

    next_limit = (
        min(desired, capacity)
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
                "exceptions and supporting evidence. "
                "Verify every field against the original schema."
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
    - Invalid JSON is never silently fabricated or repaired.
    - Truncated and filtered replies are rejected.
    - Correction attempts remain explicitly bounded.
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

    settings = get_settings()
    if getattr(settings, "groq_native_contract_schema", False):
        native_format = contract_response_format(
            schema, enabled=True,
            model=request_kwargs.get("model") or settings.groq_model,
        )
        if native_format is not None:
            request_kwargs["response_format"] = native_format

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

        # Never accept provider-filtered output.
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

        # Recover from incomplete generation by expanding
        # the output reservation within available capacity.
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

            request_kwargs = _increase_output_limit(
                request_kwargs,
                convo,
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

            # Use schema-aware correction instructions.
            # In particular, invalid contractual enum values
            # receive the exact allowed ClauseType values.
            correction = (
                _correction_instruction(
                    exc,
                    schema,
                )
                + contract_rules
            )

            convo = _build_correction_retry(
                base_convo=base_convo,
                previous_reply=result.text,
                correction=correction,
            )

            capacity = (
                _available_output_capacity(convo, request_kwargs["response_format"])
                if request_kwargs.get("response_format") is not None
                else _available_output_capacity(convo)
            )

            output_limit = _resolve_output_limit(
                request_kwargs
            )

            # Remove previous model output when it would
            # exceed the available token capacity.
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

            logger.info(
                "Structured-output recovery scheduled: "
                "schema=%s next_attempt=%d/%d "
                "output_limit=%d",
                schema.__name__,
                attempt + 1,
                max_attempts,
                output_limit,
            )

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
        f"No valid {schema.__name__} output "
        f"after {max_attempts} attempts"
    )
