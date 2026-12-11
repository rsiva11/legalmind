"""Compact structured prompts and bounded, privacy-conscious retries."""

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
    """The model never produced valid JSON for the requested schema."""


class OutputTruncated(StructuredOutputError):
    """The reply hit its output limit before producing valid JSON."""


def _extract_json(text: str) -> dict:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("No JSON object found in the reply")
    return json.loads(text[start : end + 1])


@lru_cache(maxsize=128)
def _schema_instruction(schema: type[BaseModel]) -> str:
    # Preserve all schema constraints, descriptions and property names.
    compact = json.dumps(
        schema.model_json_schema(),
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return (
        "Respond with ONE JSON object and nothing else: no prose, no markdown fences. "
        "It must validate against this JSON Schema:\n" + compact
    )


def _with_schema_instruction(
    messages: list[dict[str, str]], schema: type[BaseModel]
) -> list[dict[str, str]]:
    instruction = _schema_instruction(schema)
    out = [dict(message) for message in messages]
    if out and out[0]["role"] == "system":
        out[0]["content"] += "\n\n" + instruction
    else:
        out.insert(0, {"role": "system", "content": instruction})
    return out


def _error_locations(exc: Exception) -> str:
    """Report error categories without echoing model-controlled keys or values."""
    if not isinstance(exc, ValidationError):
        return ""
    categories = sorted({
        error["type"]
        for error in exc.errors(include_input=False, include_context=False, include_url=False)
    })[:8]
    return " | errors=" + ", ".join(categories)


async def chat_structured(
    messages: list[dict[str, str]],
    schema: type[T],
    *,
    max_attempts: int = 2,
    **chat_kwargs,
) -> T:
    if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or max_attempts < 1:
        raise ValueError("max_attempts must be a positive integer")

    base = _with_schema_instruction(messages, schema)
    convo = base

    for attempt in range(1, max_attempts + 1):
        result = await chat(convo, **chat_kwargs)
        try:
            return schema.model_validate(_extract_json(result.text))
        except ValueError as exc:
            logger.warning(
                "Structured output invalid (attempt %d/%d): %s | "
                "reply_chars=%d finish_reason=%s completion_tokens=%d%s",
                attempt, max_attempts, type(exc).__name__, len(result.text),
                result.finish_reason, result.completion_tokens, _error_locations(exc),
            )

            if result.finish_reason == "length":
                current_limit = chat_kwargs.get("max_tokens")
                if (
                    attempt >= max_attempts
                    or not isinstance(current_limit, int)
                    or isinstance(current_limit, bool)
                    or current_limit <= 0
                ):
                    raise OutputTruncated(
                        "The reply hit the output limit before the JSON was complete"
                    ) from None
                chat_kwargs = {
                    **chat_kwargs,
                    "max_tokens": max(current_limit + 1, current_limit * 3 // 2),
                }
                correction = (
                    "Your previous response was truncated. Return the complete JSON object "
                    "matching the schema. Keep descriptions and quotations concise, "
                    "but preserve every supported finding. Return JSON only."
                )
            else:
                correction = (
                    "Your previous response was invalid. Return a complete JSON object "
                    "matching all required fields, types and constraints. "
                    "Use only the original supplied evidence. Return JSON only."
                )

            if attempt < max_attempts:
                # Do not replay invalid output, validation values or accumulated retries.
                convo = [*base, {"role": "user", "content": correction}]

    raise StructuredOutputError(f"No valid output after {max_attempts} attempts")
