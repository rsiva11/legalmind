"""Pydantic schemas for rule governance."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

RuleSetType = Literal["compliance", "risk"]

RuleSetStatus = Literal[
    "example",
    "under_review",
    "approved",
    "expired",
    "revoked",
]

_RULE_SET_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_VERSION = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")
_JURISDICTION = re.compile(r"^[A-Z]{2}$")
_CONTRACT_TYPE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


class RuleSource(BaseModel):
    """Source information for a rule set."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=3, max_length=200)
    reference: str = Field(min_length=2, max_length=200)


class RuleApproval(BaseModel):
    """Approval metadata for a rule set."""

    model_config = ConfigDict(extra="forbid")

    approved_by: str | None = Field(default=None, max_length=200)
    approved_on: date | None = None


class RuleValidity(BaseModel):
    """Effective validity period for a rule set."""

    model_config = ConfigDict(extra="forbid")

    effective_from: date
    effective_until: date | None = None

    @model_validator(mode="after")
    def validate_date_range(self) -> RuleValidity:
        if (
            self.effective_until is not None
            and self.effective_until < self.effective_from
        ):
            raise ValueError(
                "effective_until cannot precede effective_from"
            )
        return self


class RuleSetEntry(BaseModel):
    """Governance metadata for one compliance or risk rule set."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str = Field(min_length=3, max_length=200)
    version: str
    type: RuleSetType

    # Relative to the parent of the rule_registry directory.
    file: str

    sha256: str

    jurisdiction: str
    contract_types: list[str] = Field(min_length=1)

    status: RuleSetStatus
    production_allowed: bool = False

    source: RuleSource
    approval: RuleApproval
    validity: RuleValidity

    @field_validator("id")
    @classmethod
    def validate_id(cls, value: str) -> str:
        if not _RULE_SET_ID.fullmatch(value):
            raise ValueError(
                "id must contain lowercase letters, digits and hyphens"
            )
        return value

    @field_validator("version")
    @classmethod
    def validate_version(cls, value: str) -> str:
        if not _VERSION.fullmatch(value):
            raise ValueError(
                "version must use semantic version format, e.g. 1.0.0"
            )
        return value

    @field_validator("file")
    @classmethod
    def validate_file(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("file cannot be empty")

        if "\\" in value:
            raise ValueError("file must use forward-slash separators")

        path = Path(value)

        if path.is_absolute():
            raise ValueError("file must be a relative path")

        if any(part in {"", ".", ".."} for part in value.split("/")):
            raise ValueError("file contains an unsafe path component")

        if path.suffix.lower() not in {".yaml", ".yml"}:
            raise ValueError("rule file must have a YAML extension")

        return value

    @field_validator("sha256")
    @classmethod
    def validate_sha256(cls, value: str) -> str:
        value = value.strip().lower()

        if not _SHA256.fullmatch(value):
            raise ValueError(
                "sha256 must contain 64 hexadecimal characters"
            )

        return value

    @field_validator("jurisdiction")
    @classmethod
    def validate_jurisdiction(cls, value: str) -> str:
        value = value.strip().upper()

        if not _JURISDICTION.fullmatch(value):
            raise ValueError(
                "jurisdiction must be a two-letter uppercase code"
            )

        return value

    @field_validator("contract_types")
    @classmethod
    def validate_contract_types(
        cls,
        values: list[str],
    ) -> list[str]:
        normalized = [value.strip().lower() for value in values]

        if any(not _CONTRACT_TYPE.fullmatch(value) for value in normalized):
            raise ValueError("contract_types contains an invalid identifier")

        if len(normalized) != len(set(normalized)):
            raise ValueError("duplicate contract types")

        return normalized

    @model_validator(mode="after")
    def validate_governance_metadata(self) -> RuleSetEntry:
        if self.status == "approved":
            if not self.approval.approved_by:
                raise ValueError(
                    "approved rule sets require approved_by"
                )

            if self.approval.approved_on is None:
                raise ValueError(
                    "approved rule sets require approved_on"
                )

        if self.production_allowed and self.status != "approved":
            raise ValueError(
                "production_allowed requires approved status"
            )

        return self


class RuleRegistry(BaseModel):
    """Root schema for the rule registry manifest."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1]
    rule_sets: list[RuleSetEntry] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_rule_sets(self) -> RuleRegistry:
        ids = [entry.id for entry in self.rule_sets]

        if len(ids) != len(set(ids)):
            raise ValueError("duplicate rule set IDs")

        files = [entry.file.casefold() for entry in self.rule_sets]

        if len(files) != len(set(files)):
            raise ValueError("duplicate rule set files")

        return self


class LoadedRuleRegistry(BaseModel):
    """A validated registry with its associated data directory."""

    model_config = ConfigDict(extra="forbid")

    data_directory: str
    rule_sets: list[RuleSetEntry]

    @property
    def rule_set_ids(self) -> list[str]:
        return [entry.id for entry in self.rule_sets]

    def get(self, rule_set_id: str) -> RuleSetEntry | None:
        return next(
            (
                entry
                for entry in self.rule_sets
                if entry.id == rule_set_id
            ),
            None,
        )

    def path_of(self, entry: RuleSetEntry) -> Path:
        """Resolve a registered rule file relative to the data directory."""
        if entry not in self.rule_sets:
            raise ValueError("rule set does not belong to this registry")

        return Path(self.data_directory) / entry.file