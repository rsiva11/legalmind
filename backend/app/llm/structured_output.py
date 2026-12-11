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


class StructuredOutputError(Exception):
    """The model never produced valid schema-compatible JSON."""


class OutputTruncated(StructuredOutputError):
    """The model exhausted its output budget."""


def _extract_json(text: str) -> dict:
    text = re.sub(
        r"^```(?:json)?\s*|\s*```$",
        "",
        text.strip(),
    )

    start = text.find("{")
    end = text.rfind("}")

    if start == -1 or end <= start:
        raise ValueError("No JSON object found in the reply")

    payload = json.loads(text[start:end + 1])

    if not isinstance(payload, dict):
        raise ValueError("Expected a JSON object")

    return payload


@lru_cache(maxsize=128)
def _schema_json(schema: type[BaseModel]) -> str:
    return json.dumps(
        schema.model_json_schema(),
        separators=(",", ":"),
        ensure_ascii=False,
    )


def _with_schema_instruction(
    messages: list[dict[str, str]],
    schema: type[BaseModel],
) -> list[dict[str, str]]:

    instruction = (
        "Return ONE complete JSON object and nothing else. "
        "All schema constraints are mandatory. "
        "Use concise values and compact JSON. "
        "Validate every string length and array length. "
        "JSON Schema:\n"
        + _schema_json(schema)
    )

    out = [dict(message) for message in messages]

    if out and out[0]["role"] == "system":
        out[0]["content"] += "\n\n" + instruction
    else:
        out.insert(
            0,
            {
                "role": "system",
                "content": instruction,
            },
        )

    return out


def _validation_errors(exc: Exception) -> list[dict]:
    if not isinstance(exc, ValidationError):
        return []

    return exc.errors(
        include_input=False,
        include_context=True,
        include_url=False,
    )[:8]


def _error_locations(exc: Exception) -> str:
    errors = _validation_errors(exc)

    if not errors:
        return ""

    parts = []

    for error in errors:
        location = ".".join(
            str(part) for part in error["loc"]
        )

        parts.append(
            f"{location}:{error['type']}"
        )

    return " | errors=" + ", ".join(parts)


def _correction_instruction(exc: Exception) -> str:
    if not isinstance(exc, ValidationError):
        return (
            "The previous reply was not valid JSON. "
            "Return one COMPLETE JSON object matching the schema."
        )

    corrections = []

    for error in _validation_errors(exc):
        location = ".".join(
            str(part) for part in error["loc"]
        )

        error_type = error["type"]
        context = error.get("ctx") or {}

        if error_type == "string_too_long":
            limit = context.get("max_length")

            if isinstance(limit, int):
                corrections.append(
                    f"{location}: maximum {limit} characters."
                )
            else:
                corrections.append(
                    f"{location}: shorten to the schema limit."
                )

        elif error_type == "string_too_short":
            limit = context.get("min_length")

            if isinstance(limit, int):
                corrections.append(
                    f"{location}: minimum {limit} characters."
                )
            else:
                corrections.append(
                    f"{location}: satisfy the minimum length."
                )

        elif error_type == "too_long":
            limit = context.get("max_length")

            if isinstance(limit, int):
                corrections.append(
                    f"{location}: maximum {limit} items."
                )
            else:
                corrections.append(
                    f"{location}: satisfy the array limit."
                )

        elif error_type == "missing":
            corrections.append(
                f"{location}: required field is missing."
            )

        else:
            corrections.append(
                f"{location}: correct {error_type}."
            )

    return (
        "The previous JSON failed schema validation.\n"
        + "\n".join(corrections)
        + "\nCorrect every invalid field. "
        "Preserve supported information. "
        "Return only the corrected COMPLETE JSON object."
    )


def _contract_constraints(
    schema: type[BaseModel],
) -> str:

    if not schema.__module__.startswith(
        "app.agents.contract."
    ):
        return ""

    return (
        " Every evidence quote must be an exact substring "
        "of the referenced evidence and at most 300 characters. "
        "Prefer quotations shorter than 150 characters. "
        "Never copy entire paragraphs. "
        "Use concise summaries and one evidence reference "
        "when sufficient."
    )


async def chat_structured(
    messages: list[dict[str, str]],
    schema: type[T],
    *,
    max_attempts: int = 2,
    **chat_kwargs,
) -> T:

    if max_attempts < 1:
        raise ValueError(
            "max_attempts must be at least one"
        )

    base_convo = _with_schema_instruction(
        messages,
        schema,
    )

    convo = base_convo

    contract_rules = _contract_constraints(schema)

    for attempt in range(1, max_attempts + 1):

        result = await chat(
            convo,
            **chat_kwargs,
        )

        try:
            return schema.model_validate(
                _extract_json(result.text)
            )

        except (ValueError, ValidationError) as exc:

            logger.warning(
                "Structured output invalid "
                "(attempt %d/%d): %s | "
                "reply_chars=%d finish_reason=%s "
                "completion_tokens=%d%s",
                attempt,
                max_attempts,
                type(exc).__name__,
                len(result.text),
                result.finish_reason,
                result.completion_tokens,
                _error_locations(exc),
            )

            if attempt >= max_attempts:

                if result.finish_reason == "length":
                    raise OutputTruncated(
                        "Output token limit exhausted"
                    ) from None

                raise StructuredOutputError(
                    f"No valid output after "
                    f"{max_attempts} attempts"
                ) from None

            correction = _correction_instruction(exc)

            if result.finish_reason == "length":

                current_limit = chat_kwargs.get(
                    "max_tokens"
                )

                if (
                    not isinstance(current_limit, int)
                    or isinstance(current_limit, bool)
                    or current_limit <= 0
                ):
                    raise OutputTruncated(
                        "Cannot increase output token budget"
                    ) from None

                next_limit = max(
                    current_limit + 1,
                    int(current_limit * 1.5),
                )

                chat_kwargs = {
                    **chat_kwargs,
                    "max_tokens": next_limit,
                }

                convo = base_convo + [
                    {
                        "role": "user",
                        "content": (
                            "Your previous reply was truncated. "
                            "Return the COMPLETE JSON object. "
                            "Use compact JSON and concise values. "
                            + correction
                            + contract_rules
                        ),
                    }
                ]

                continue

            if len(result.text) <= 1500:

                convo = base_convo + [
                    {
                        "role": "assistant",
                        "content": result.text,
                    },
                    {
                        "role": "user",
                        "content": (
                            correction + contract_rules
                        ),
                    },
                ]

            else:

                convo = base_convo + [
                    {
                        "role": "user",
                        "content": (
                            correction + contract_rules
                        ),
                    }
                ]

    raise StructuredOutputError(
        f"No valid output after {max_attempts} attempts"
    )