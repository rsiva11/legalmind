
"""Application service for selecting and loading governed rule sets."""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Generic, TypeVar

import yaml
from pydantic import TypeAdapter, ValidationError

from app.config import get_settings
from app.rule_governance.registry import load_registry
from app.rule_governance.schemas import (
    LoadedRuleRegistry,
    RuleSetEntry,
    RuleSetType,
)
from app.rule_governance.validator import (
    RuleValidationError,
    validate_rule_set_for_use,
)
from app.schemas.compliance import ComplianceRule
from app.schemas.risk import RiskRule
from app.services.auth_service import AuthService


RuleT = TypeVar("RuleT", ComplianceRule, RiskRule)


@dataclass(frozen=True)
class ValidatedRuleSet(Generic[RuleT]):
    """Rules loaded from one validated registry entry."""

    entry: RuleSetEntry
    rules: list[RuleT]
    file_path: Path

    @property
    def rule_set_id(self) -> str:
        return self.entry.id

    @property
    def version(self) -> str:
        return self.entry.version

    @property
    def sha256(self) -> str:
        return self.entry.sha256


class RuleGovernanceService:
    """
    Select and load rules through the governance registry.

    Production selection is automatic and requires exactly one matching,
    approved, production-allowed rule set.

    Development and testing may use example rule sets.
    """

    def __init__(
        self,
        *,
        registry_dir: Path | str | None = None,
        app_env: str | None = None,
        auth_service: AuthService | None = None,
    ) -> None:
        settings = get_settings()

        self.registry_dir = (
            Path(registry_dir)
            if registry_dir is not None
            else Path(settings.rule_registry_dir)
        )
        self.app_env = (
            app_env if app_env is not None else settings.app_env
        ).strip().lower()
        self.auth_service = auth_service

    def _eligible_entries(
        self,
        registry: LoadedRuleRegistry,
        *,
        rule_type: RuleSetType,
        jurisdiction: str,
        contract_type: str,
        today: date,
    ) -> list[RuleSetEntry]:
        """Find entries matching the requested analysis scope."""

        production = self.app_env not in {
            "development",
            "testing",
            "test",
        }

        matches: list[RuleSetEntry] = []

        for entry in registry.rule_sets:
            if entry.type != rule_type:
                continue

            if entry.jurisdiction != jurisdiction:
                continue

            if contract_type not in entry.contract_types:
                continue

            if entry.status in {"expired", "revoked", "under_review"}:
                continue

            if today < entry.validity.effective_from:
                continue

            if (
                entry.validity.effective_until is not None
                and today > entry.validity.effective_until
            ):
                continue

            if production:
                if (
                    entry.status != "approved"
                    or not entry.production_allowed
                ):
                    continue
            elif entry.status not in {"example", "approved"}:
                continue

            matches.append(entry)

        return matches

    def _select_entry(
        self,
        registry: LoadedRuleRegistry,
        *,
        rule_type: RuleSetType,
        jurisdiction: str,
        contract_type: str,
        today: date,
    ) -> RuleSetEntry:
        """Select exactly one eligible rule set or fail explicitly."""

        matches = self._eligible_entries(
            registry,
            rule_type=rule_type,
            jurisdiction=jurisdiction,
            contract_type=contract_type,
            today=today,
        )

        if not matches:
            raise RuleValidationError(
                (
                    "No eligible rule set found for "
                    f"type={rule_type}, jurisdiction={jurisdiction}, "
                    f"contract_type={contract_type}"
                ),
                code="rule_set_not_found",
            )

        if len(matches) > 1:
            matching_ids = sorted(entry.id for entry in matches)

            raise RuleValidationError(
                (
                    "Multiple eligible rule sets match this analysis. "
                    "Configure an explicit selection policy. "
                    f"Matching IDs: {matching_ids}"
                ),
                code="rule_set_ambiguous",
            )

        return matches[0]

    @staticmethod
    def _adapter_for(
        rule_type: RuleSetType,
    ) -> TypeAdapter:
        """Return the Pydantic adapter for the requested rule type."""

        if rule_type == "compliance":
            return TypeAdapter(list[ComplianceRule])

        if rule_type == "risk":
            return TypeAdapter(list[RiskRule])

        raise RuleValidationError(
            f"Unsupported rule set type: {rule_type}",
            code="unsupported_rule_set_type",
        )

    @staticmethod
    def _parse_rule_file(
        path: Path,
        entry: RuleSetEntry,
        rule_type: RuleSetType,
    ) -> list[ComplianceRule] | list[RiskRule]:
        """Read, integrity-check and validate the YAML rule list."""

        try:
            content = path.read_bytes()
        except OSError:
            raise RuleValidationError(
                "Validated rule file could not be read",
                code="rule_file_unreadable",
            ) from None

        # Recheck the exact bytes being parsed to reduce the risk of
        # file changes between the governance check and YAML parsing.
        actual_hash = hashlib.sha256(content).hexdigest()

        if not hmac.compare_digest(actual_hash, entry.sha256):
            raise RuleValidationError(
                f"SHA-256 verification failed for rule set '{entry.id}'",
                code="rule_file_checksum_mismatch",
            )

        try:
            raw = yaml.safe_load(content.decode("utf-8"))
        except (yaml.YAMLError, UnicodeDecodeError):
            raise RuleValidationError(
                f"Rule file for '{entry.id}' contains invalid YAML",
                code="rule_file_invalid_yaml",
            ) from None

        if not isinstance(raw, list) or not raw:
            raise RuleValidationError(
                f"Rule file for '{entry.id}' must contain a non-empty YAML list",
                code="rule_file_invalid_structure",
            )

        try:
            rules = RuleGovernanceService._adapter_for(
                rule_type
            ).validate_python(raw)
        except ValidationError:
            raise RuleValidationError(
                f"Rule file for '{entry.id}' contains invalid rule definitions",
                code="rule_file_invalid_rules",
            ) from None

        rule_ids = [rule.id for rule in rules]

        if len(rule_ids) != len(set(rule_ids)):
            raise RuleValidationError(
                f"Rule set '{entry.id}' contains duplicate rule IDs",
                code="rule_file_duplicate_rule_ids",
            )

        return rules

    async def load_rules(
        self,
        *,
        rule_type: RuleSetType,
        jurisdiction: str,
        contract_type: str,
        today: date | None = None,
    ) -> ValidatedRuleSet:
        """
        Automatically select, validate and load one matching rule set.

        The caller must supply the jurisdiction and contract type derived
        from the analysis request or trusted application context.
        """

        normalized_jurisdiction = jurisdiction.strip().upper()
        normalized_contract_type = contract_type.strip().lower()

        if not normalized_jurisdiction or not normalized_contract_type:
            raise RuleValidationError(
                "Jurisdiction and contract type are required",
                code="rule_selection_scope_missing",
            )

        current_date = today or date.today()

        registry = load_registry(self.registry_dir)

        entry = self._select_entry(
            registry,
            rule_type=rule_type,
            jurisdiction=normalized_jurisdiction,
            contract_type=normalized_contract_type,
            today=current_date,
        )

        verified_path = await validate_rule_set_for_use(
            registry,
            entry,
            app_env=self.app_env,
            auth_service=self.auth_service,
            today=current_date,
        )

        rules = self._parse_rule_file(
            verified_path,
            entry,
            rule_type,
        )

        return ValidatedRuleSet(
            entry=entry,
            rules=rules,
            file_path=verified_path,
        )

    async def load_compliance_rules(
        self,
        *,
        jurisdiction: str,
        contract_type: str,
        today: date | None = None,
    ) -> ValidatedRuleSet[ComplianceRule]:
        """Load the automatically selected compliance rule set."""

        return await self.load_rules(
            rule_type="compliance",
            jurisdiction=jurisdiction,
            contract_type=contract_type,
            today=today,
        )

    async def load_risk_rules(
        self,
        *,
        jurisdiction: str,
        contract_type: str,
        today: date | None = None,
    ) -> ValidatedRuleSet[RiskRule]:
        """Load the automatically selected risk rule set."""

        return await self.load_rules(
            rule_type="risk",
            jurisdiction=jurisdiction,
            contract_type=contract_type,
            today=today,
        )
