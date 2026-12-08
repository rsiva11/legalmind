"""Loading and querying the rule governance registry."""

from __future__ import annotations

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

MANIFEST_NAME = "manifest.yaml"


def _validation_problems(exc: ValidationError) -> list[str]:
    problems: list[str] = []

    for error in exc.errors():
        location = ".".join(str(part) for part in error["loc"])
        problems.append(
            f"{location or 'manifest'}: {error['msg']}"
        )

    return problems


def load_registry(
    directory: Path | str | None = None,
) -> LoadedRuleRegistry:
    """
    Load and validate the rule registry.

    `directory` identifies the rule_registry folder.
    Rule-file paths are relative to its parent data directory.
    """
    settings = get_settings()

    base = Path(
        directory if directory is not None
        else settings.rule_registry_dir
    )

    if base.is_symlink() or not base.is_dir():
        raise RuleRegistryError(
            "Rule registry directory is unavailable"
        )

    manifest_path = base / MANIFEST_NAME

    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise RuleRegistryError(
            "manifest.yaml is missing or unavailable"
        )

    try:
        raw = yaml.safe_load(
            manifest_path.read_text(encoding="utf-8")
        )
    except (yaml.YAMLError, UnicodeDecodeError, OSError):
        raise RuleRegistryError(
            "manifest.yaml could not be read or parsed"
        ) from None

    if not isinstance(raw, dict):
        raise RuleRegistryError(
            "manifest.yaml must contain a YAML mapping"
        )

    try:
        registry = RuleRegistry.model_validate(raw)
    except ValidationError as exc:
        problems = _validation_problems(exc)
        raise RuleRegistryError(
            "Invalid rule registry: " + "; ".join(problems)
        ) from None

    return LoadedRuleRegistry(
        data_directory=str(base.parent.resolve()),
        rule_sets=registry.rule_sets,
    )


def get_rule_set(
    registry: LoadedRuleRegistry,
    rule_set_id: str,
) -> RuleSetEntry:
    """Get one registered rule set by ID."""
    entry = registry.get(rule_set_id)

    if entry is None:
        raise RuleSetNotFoundError(rule_set_id)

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