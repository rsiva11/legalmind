
"""Validated structured LLM output with bounded correction retries."""

import json
import logging
import re
from functools import lru_cache
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from app.llm.groq_client import chat


logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

_MAX_REPORTED_ERRORS = 8
_MAX_RETRY_REPLY_CHARS = 1500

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
    """The model did not produce valid structured output."""


class OutputTruncated(StructuredOutputError):
    """The model exhausted its output token budget."""


def _reject_duplicate_keys(
    pairs: list[tuple[str, object]],
) -> dict:
    """Reject ambiguous JSON objects containing duplicate keys."""

    result = {}

    for key, value in pairs:
        if key in result:
            raise ValueError(
                "Duplicate JSON object key"
            )

        result[key] = value

    return result


def _reject_nonfinite(value: str):
    """Reject non-standard JSON numeric constants."""

    raise ValueError(
        "Non-finite JSON numeric constant"
    )


def _extract_json(text: str) -> dict:
    """Parse a complete JSON object without repairing its contents."""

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


def _compact_schema(node):
    """Remove redundant schema titles without changing constraints.

    Property names, descriptions, defaults, references, enums,
    required fields and validation constraints are preserved.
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
                result[key] = _compact_schema(value)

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
    """Cache compact JSON schemas by model type."""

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
    """Attach the output schema without mutating caller messages."""

    instruction = (
        "Return one complete JSON object matching this schema. "
        "All constraints are mandatory.\n"
        + _schema_json(schema)
    )

    output = [
        dict(message)
        for message in messages
    ]

    if output and output[0]["role"] == "system":
        output[0]["content"] += (
            "\n\n" + instruction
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
    """Extract bounded validation metadata without input values."""

    if not isinstance(exc, ValidationError):
        return []

    return exc.errors(
        include_input=False,
        include_context=True,
        include_url=False,
    )[:_MAX_REPORTED_ERRORS]


def _safe_location(
    location: tuple,
) -> str:
    """Prevent arbitrary model-generated keys entering diagnostics."""

    parts = []

    for part in location:

        if isinstance(part, int):
            parts.append(str(part))

        elif (
            isinstance(part, str)
            and _SAFE_LOCATION_PATTERN.fullmatch(part)
        ):
            parts.append(part)

        else:
            parts.append("<field>")

    return ".".join(parts) or "<root>"


def _error_locations(
    exc: Exception,
) -> str:

    errors = _validation_errors(exc)

    if not errors:
        return ""

    parts = [
        (
            f"{_safe_location(error['loc'])}:"
            f"{error['type']}"
        )
        for error in errors
    ]

    return " | errors=" + ", ".join(parts)


def _correction_instruction(
    exc: Exception,
) -> str:

    if not isinstance(exc, ValidationError):
        return (
            "The previous reply was invalid JSON. "
            "Return one COMPLETE schema-valid JSON object."
        )

    corrections = []

    for error in _validation_errors(exc):

        location = _safe_location(
            error["loc"]
        )

        error_type = error["type"]
        context = error.get("ctx") or {}

        if error_type == "string_too_long":

            limit = context.get("max_length")

            instruction = (
                f"maximum {limit} characters"
                if isinstance(limit, int)
                else "satisfy the maximum string length"
            )

        elif error_type == "string_too_short":

            limit = context.get("min_length")

            instruction = (
                f"minimum {limit} characters"
                if isinstance(limit, int)
                else "satisfy the minimum string length"
            )

        elif error_type == "too_long":

            limit = context.get("max_length")

            instruction = (
                f"maximum {limit} items"
                if isinstance(limit, int)
                else "satisfy the maximum array length"
            )

        elif error_type == "too_short":

            limit = context.get("min_length")

            instruction = (
                f"minimum {limit} items"
                if isinstance(limit, int)
                else "satisfy the minimum array length"
            )

        elif error_type == "missing":

            instruction = (
                "required field is missing"
            )

        else:

            instruction = (
                f"correct {error_type}"
            )

        corrections.append(
            f"{location}: {instruction}."
        )

    return (
        "The previous response failed schema validation.\n"
        + "\n".join(corrections)
        + "\nCorrect all invalid fields. "
        "Preserve supported information. "
        "Return one COMPLETE JSON object."
    )


def _contract_constraints(
    schema: type[BaseModel],
) -> str:

    if not schema.__module__.startswith(
        "app.agents.contract."
    ):
        return ""

    return (
        " Evidence quotes must be exact passages from "
        "the referenced evidence, with 3-300 characters. "
        "Prefer the shortest quote supporting the complete "
        "finding. Never fabricate or paraphrase quotations."
    )


def _increase_output_limit(
    chat_kwargs: dict,
) -> dict:
    """Increase an explicit output budget for a truncation retry."""

    current = chat_kwargs.get(
        "max_tokens"
    )

    if (
        isinstance(current, bool)
        or not isinstance(current, int)
        or current <= 0
    ):
        raise OutputTruncated(
            "Cannot increase output token budget"
        ) from None

    next_limit = max(
        current + 1,
        int(current * 1.5),
    )

    return {
        **chat_kwargs,
        "max_tokens": next_limit,
    }


async def chat_structured(
    messages: list[dict[str, str]],
    schema: type[T],
    *,
    max_attempts: int = 2,
    **chat_kwargs,
) -> T:
    """Generate and validate structured output.

    Guarantees:
    - Every returned result passes Pydantic validation.
    - Truncated responses are never accepted.
    - Invalid output receives bounded correction retries.
    - No unsupported content is silently repaired.
    - Provider and budget exceptions propagate normally.
    - Caller messages are not mutated.
    """

    if (
        isinstance(max_attempts, bool)
        or not isinstance(max_attempts, int)
        or max_attempts < 1
    ):
        raise ValueError(
            "max_attempts must be a positive integer"
        )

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

    for attempt in range(
        1,
        max_attempts + 1,
    ):

        result = await chat(
            convo,
            **request_kwargs,
        )

        truncated = (
            result.finish_reason == "length"
        )

        if truncated:

            logger.warning(
                "Structured output truncated "
                "schema=%s attempt=%d/%d "
                "reply_chars=%d completion_tokens=%d "
                "output_limit=%s",
                schema.__name__,
                attempt,
                max_attempts,
                len(result.text),
                result.completion_tokens,
                request_kwargs.get("max_tokens"),
            )

            if attempt >= max_attempts:
                raise OutputTruncated(
                    "Output token limit exhausted"
                ) from None

            request_kwargs = (
                _increase_output_limit(
                    request_kwargs
                )
            )

            convo = base_convo + [
                {
                    "role": "user",
                    "content": (
                        "The previous response was truncated. "
                        "Return one COMPLETE JSON object. "
                        "Use concise values and compact JSON. "
                        "Preserve material information."
                        + contract_rules
                    ),
                }
            ]

            continue

        try:

            payload = _extract_json(
                result.text
            )

            validated = schema.model_validate(
                payload
            )

        except ValueError as exc:

            logger.warning(
                "Structured output invalid "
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

            if (
                0 < len(result.text)
                <= _MAX_RETRY_REPLY_CHARS
            ):

                convo = base_convo + [
                    {
                        "role": "assistant",
                        "content": result.text,
                    },
                    {
                        "role": "user",
                        "content": correction,
                    },
                ]

            else:

                convo = base_convo + [
                    {
                        "role": "user",
                        "content": correction,
                    }
                ]

            continue

        if attempt > 1:

            logger.info(
                "Structured output recovered "
                "schema=%s attempts=%d "
                "completion_tokens=%d",
                schema.__name__,
                attempt,
                result.completion_tokens,
            )

        return validated

    raise StructuredOutputError(
        f"No valid output after "
        f"{max_attempts} attempts"
    )
