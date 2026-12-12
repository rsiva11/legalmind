
"""Content-aware loading of the rule governance registry."""

from __future__ import annotations

import logging

from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import ValidationError

from app.config import get_settings
from app.rule_governance.exceptions import (
    RuleRegistryError,
    RuleSetNotFoundError,
)
from app.rule_governance.schemas import (
    LoadedRuleRegistry,
    RuleRegistry,
    RuleSetEntry,
    RuleSetType,
)


logger = logging.getLogger(__name__)

MANIFEST_NAME = "manifest.yaml"

REGISTRY_CACHE_SIZE = 16


def _validation_problems(
    exc: ValidationError,
) -> list[str]:
    """Extract schema validation diagnostics."""

    problems: list[str] = []

    for error in exc.errors(
        include_input=False,
        include_url=False,
    ):
        location = ".".join(
            str(part)
            for part in error["loc"]
        )

        problems.append(
            f"{location or 'manifest'}: "
            f"{error['msg']}"
        )

    return problems


@lru_cache(maxsize=REGISTRY_CACHE_SIZE)
def _parse_registry(
    content: bytes,
) -> RuleRegistry:
    """Parse and validate an exact manifest snapshot.

    Changed file contents automatically create a new
    cache identity. Failed validation is never cached.
    """

    try:
        raw = yaml.safe_load(
            content.decode("utf-8")
        )

    except (
        yaml.YAMLError,
        UnicodeDecodeError,
    ):
        raise RuleRegistryError(
            "manifest.yaml could not be read or parsed"
        ) from None

    if not isinstance(raw, dict):
        raise RuleRegistryError(
            "manifest.yaml must contain a YAML mapping"
        )

    try:
        registry = RuleRegistry.model_validate(
            raw
        )

    except ValidationError as exc:
        problems = _validation_problems(exc)

        raise RuleRegistryError(
            "Invalid rule registry: "
            + "; ".join(problems)
        ) from None

    logger.debug(
        "Rule registry parsed: rule_sets=%d",
        len(registry.rule_sets),
    )

    return registry


def load_registry(
    directory: Path | str | None = None,
) -> LoadedRuleRegistry:
    """Read the current manifest and reuse validated parsing.

    Filesystem checks are performed on every invocation.
    Registry selection and approval decisions are never
    cached by this function.
    """

    settings = get_settings()

    base = Path(
        directory
        if directory is not None
        else settings.rule_registry_dir
    )

    if base.is_symlink() or not base.is_dir():
        raise RuleRegistryError(
            "Rule registry directory is unavailable"
        )

    manifest_path = base / MANIFEST_NAME

    if (
        manifest_path.is_symlink()
        or not manifest_path.is_file()
    ):
        raise RuleRegistryError(
            "manifest.yaml is missing or unavailable"
        )

    try:
        content = manifest_path.read_bytes()

        data_directory = str(
            base.parent.resolve(strict=True)
        )

    except OSError:
        raise RuleRegistryError(
            "manifest.yaml could not be read or parsed"
        ) from None

    cached_registry = _parse_registry(
        content
    )

    # Never expose mutable cached Pydantic instances.
    return LoadedRuleRegistry(
        data_directory=data_directory,
        rule_sets=[
            entry.model_copy(deep=True)
            for entry in cached_registry.rule_sets
        ],
    )


def get_rule_set(
    registry: LoadedRuleRegistry,
    rule_set_id: str,
) -> RuleSetEntry:
    """Resolve a registered rule set by identity."""

    entry = registry.get(
        rule_set_id
    )

    if entry is None:
        raise RuleSetNotFoundError(
            rule_set_id
        )

    return entry


def get_rule_sets_by_type(
    registry: LoadedRuleRegistry,
    rule_type: RuleSetType,
) -> list[RuleSetEntry]:
    """Return registered rule sets matching a type."""

    return [
        entry
        for entry in registry.rule_sets
        if entry.type == rule_type
    ]


def clear_registry_cache() -> None:
    """Explicitly invalidate cached registry parsing."""

    _parse_registry.cache_clear()


def registry_cache_stats() -> dict[str, int]:
    """Return aggregate, non-sensitive cache diagnostics."""

    info = _parse_registry.cache_info()

    return {
        "hits": info.hits,
        "misses": info.misses,
        "max_size": REGISTRY_CACHE_SIZE,
        "current_size": info.currsize,
    }
