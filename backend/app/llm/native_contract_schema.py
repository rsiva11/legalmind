"""Strict provider schema projection for contract extraction only.

The complete Pydantic schema stays in the prompt, and local validation
remains authoritative for constraints outside the provider's schema subset.
"""
from __future__ import annotations

from typing import Any
from pydantic import BaseModel

_CONTRACT_STAGES = frozenset({
    "ContractFactsExtraction",
    "ContractClausesExtraction",
    "ContractObligationsExtraction",
})
_SUPPORTED_MODELS = frozenset({"openai/gpt-oss-120b", "openai/gpt-oss-20b"})


def contract_response_format(
    schema: type[BaseModel], *, enabled: bool, model: str
) -> dict[str, Any] | None:
    if not enabled or schema.__module__ != "app.agents.contract.schemas" or schema.__name__ not in _CONTRACT_STAGES:
        return None
    if model not in _SUPPORTED_MODELS:
        raise ValueError("Native contract extraction requires a supported GPT-OSS model")
    source = schema.model_json_schema()
    definitions = source.get("$defs", {})

    def project(node: dict, active: frozenset[str] = frozenset()) -> dict:
        if "$ref" in node:
            ref = node["$ref"]
            prefix = "#/$defs/"
            if not isinstance(ref, str) or not ref.startswith(prefix):
                raise ValueError("Unsupported native contract schema reference")
            name = ref[len(prefix):]
            if name in active or name not in definitions:
                raise ValueError("Recursive or unknown native contract schema reference")
            return project(definitions[name], active | {name})
        if any(key in node for key in ("allOf", "oneOf", "not", "if", "prefixItems")):
            raise ValueError("Unsupported native contract schema composition")
        if "anyOf" in node:
            return {"anyOf": [project(child, active) for child in node["anyOf"]]}
        kind = node.get("type")
        if kind == "object":
            props = node.get("properties")
            if not isinstance(props, dict):
                raise ValueError("Native contract schema requires named object properties")
            return {"type": "object", "properties": {
                key: project(value, active) for key, value in props.items()
            }, "required": list(props), "additionalProperties": False}
        if kind == "array":
            if not isinstance(node.get("items"), dict):
                raise ValueError("Native contract schema requires typed array items")
            return {"type": "array", "items": project(node["items"], active)}
        if kind not in {"string", "integer", "number", "boolean", "null"}:
            raise ValueError("Unsupported native contract schema type")
        result = {"type": kind}
        if "enum" in node:
            result["enum"] = node["enum"]
        elif "const" in node:
            result["enum"] = [node["const"]]
        return result

    return {"type": "json_schema", "json_schema": {
        "name": schema.__name__, "strict": True, "schema": project(source)
    }}
