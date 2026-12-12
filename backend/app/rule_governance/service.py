
"""Version-aware governed rule selection and loading."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import time

from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Generic, TypeVar

import yaml

from pydantic import (
    TypeAdapter,
    ValidationError,
)

from app.config import get_settings
from app.rule_governance.registry import (
    load_registry,
    clear_registry_cache,
    registry_cache_stats,
)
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


logger = logging.getLogger(__name__)


RuleT = TypeVar(
    "RuleT",
    ComplianceRule,
    RiskRule,
)

RULE_CACHE_SIZE = 64

DEVELOPMENT_ENVIRONMENTS = frozenset({
    "development",
    "testing",
    "test",
})


@dataclass(frozen=True)
class ValidatedRuleSet(Generic[RuleT]):
    """Rules loaded from a validated registry entry."""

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


@lru_cache(maxsize=2)
def _get_rule_adapter(
    rule_type: RuleSetType,
) -> TypeAdapter:
    """Reuse compiled Pydantic adapters."""

    if rule_type == "compliance":
        return TypeAdapter(
            list[ComplianceRule]
        )

    if rule_type == "risk":
        return TypeAdapter(
            list[RiskRule]
        )

    raise RuleValidationError(
        f"Unsupported rule set type: {rule_type}",
        code="unsupported_rule_set_type",
    )


@lru_cache(maxsize=RULE_CACHE_SIZE)
def _parse_verified_content(
    content: bytes,
    rule_type: RuleSetType,
    rule_set_id: str,
    version: str,
    expected_hash: str,
) -> tuple[ComplianceRule | RiskRule, ...]:
    """Parse an integrity-verified rule-file snapshot.

    The complete file contents and governance identity
    participate in the cache key.

    Only parsing and schema-validation results are cached.
    Approval decisions remain outside this function.
    """

    try:
        raw = yaml.safe_load(
            content.decode("utf-8")
        )

    except (
        yaml.YAMLError,
        UnicodeDecodeError,
    ):
        raise RuleValidationError(
            f"Rule file for '{rule_set_id}' "
            "contains invalid YAML",
            code="rule_file_invalid_yaml",
        ) from None

    if (
        not isinstance(raw, list)
        or not raw
    ):
        raise RuleValidationError(
            f"Rule file for '{rule_set_id}' "
            "must contain a non-empty YAML list",
            code="rule_file_invalid_structure",
        )

    try:
        rules = _get_rule_adapter(
            rule_type
        ).validate_python(raw)

    except ValidationError:
        raise RuleValidationError(
            f"Rule file for '{rule_set_id}' "
            "contains invalid rule definitions",
            code="rule_file_invalid_rules",
        ) from None

    rule_ids = [
        rule.id
        for rule in rules
    ]

    if len(rule_ids) != len(set(rule_ids)):
        raise RuleValidationError(
            f"Rule set '{rule_set_id}' "
            "contains duplicate rule IDs",
            code="rule_file_duplicate_rule_ids",
        )

    logger.debug(
        "Governed rule content parsed: "
        "type=%s rule_set_id=%s version=%s rules=%d",
        rule_type,
        rule_set_id,
        version,
        len(rules),
    )

    return tuple(rules)


def _elapsed_ms(
    started: float,
) -> int:
    """Calculate monotonic elapsed milliseconds."""

    return max(
        0,
        int(
            (time.perf_counter() - started)
            * 1000
        ),
    )


class RuleGovernanceService:
    """Select, authorize and load governed legal rules.

    Production rule selection requires exactly one
    currently eligible and approved rule set.

    Cached parsing never replaces runtime governance
    or rule integrity verification.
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
            app_env
            if app_env is not None
            else settings.app_env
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
        """Evaluate eligibility against current metadata."""

        production = (
            self.app_env
            not in DEVELOPMENT_ENVIRONMENTS
        )

        matches: list[RuleSetEntry] = []

        for entry in registry.rule_sets:

            if entry.type != rule_type:
                continue

            if entry.jurisdiction != jurisdiction:
                continue

            if (
                contract_type
                not in entry.contract_types
            ):
                continue

            if entry.status in {
                "expired",
                "revoked",
                "under_review",
            }:
                continue

            if today < entry.validity.effective_from:
                continue

            if (
                entry.validity.effective_until
                is not None
                and today
                > entry.validity.effective_until
            ):
                continue

            if production:

                if (
                    entry.status != "approved"
                    or not entry.production_allowed
                ):
                    continue

            elif entry.status not in {
                "example",
                "approved",
            }:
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
        """Resolve exactly one eligible governed rule set."""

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
                    f"type={rule_type}, "
                    f"jurisdiction={jurisdiction}, "
                    f"contract_type={contract_type}"
                ),
                code="rule_set_not_found",
            )

        if len(matches) > 1:

            matching_ids = sorted(
                entry.id
                for entry in matches
            )

            raise RuleValidationError(
                (
                    "Multiple eligible rule sets "
                    "match this analysis. Configure "
                    "an explicit selection policy. "
                    f"Matching IDs: {matching_ids}"
                ),
                code="rule_set_ambiguous",
            )

        return matches[0]

    @staticmethod
    def _adapter_for(
        rule_type: RuleSetType,
    ) -> TypeAdapter:
        """Preserve the existing adapter interface."""

        return _get_rule_adapter(
            rule_type
        )

    @staticmethod
    def _parse_rule_file(
        path: Path,
        entry: RuleSetEntry,
        rule_type: RuleSetType,
    ) -> list[ComplianceRule] | list[RiskRule]:
        """Read, verify and parse the exact current bytes."""

        if entry.type != rule_type:
            raise RuleValidationError(
                "Rule-set type mismatch",
                code="rule_set_type_mismatch",
            )

        try:
            content = path.read_bytes()

        except OSError:
            raise RuleValidationError(
                "Validated rule file could not be read",
                code="rule_file_unreadable",
            ) from None

        actual_hash = hashlib.sha256(
            content
        ).hexdigest()

        # Verify the exact bytes used for parsing.
        # This check always runs, including cache hits.
        if not hmac.compare_digest(
            actual_hash,
            entry.sha256,
        ):
            raise RuleValidationError(
                f"SHA-256 verification failed "
                f"for rule set '{entry.id}'",
                code="rule_file_checksum_mismatch",
            )

        cached_rules = _parse_verified_content(
            content,
            rule_type,
            entry.id,
            entry.version,
            entry.sha256,
        )

        # Each analysis receives independent objects.
        # Rule evaluators cannot mutate cached models.
        return [
            rule.model_copy(deep=True)
            for rule in cached_rules
        ]

    async def load_rules(
        self,
        *,
        rule_type: RuleSetType,
        jurisdiction: str,
        contract_type: str,
        today: date | None = None,
    ) -> ValidatedRuleSet:
        """Select and load current governed rules.

        Filesystem and YAML operations execute outside
        the asynchronous event loop.
        """

        started = time.perf_counter()

        normalized_jurisdiction = (
            jurisdiction.strip().upper()
        )

        normalized_contract_type = (
            contract_type.strip().lower()
        )

        if (
            not normalized_jurisdiction
            or not normalized_contract_type
        ):
            raise RuleValidationError(
                "Jurisdiction and contract type "
                "are required",
                code="rule_selection_scope_missing",
            )

        current_date = today or date.today()

        registry_started = time.perf_counter()

        # Always read the current manifest.
        # Only its validated parsing may be reused.
        registry = await asyncio.to_thread(
            load_registry,
            self.registry_dir,
        )

        registry_ms = _elapsed_ms(
            registry_started
        )

        entry = self._select_entry(
            registry,
            rule_type=rule_type,
            jurisdiction=normalized_jurisdiction,
            contract_type=normalized_contract_type,
            today=current_date,
        )

        validation_started = time.perf_counter()

        # Never cache this operation. It checks current
        # eligibility, approver authorization and integrity.
        verified_path = await validate_rule_set_for_use(
            registry,
            entry,
            app_env=self.app_env,
            auth_service=self.auth_service,
            today=current_date,
        )

        validation_ms = _elapsed_ms(
            validation_started
        )

        parsing_started = time.perf_counter()

        # Read the file again, verify its exact contents,
        # and reuse parsing only if identity is unchanged.
        rules = await asyncio.to_thread(
            self._parse_rule_file,
            verified_path,
            entry,
            rule_type,
        )

        parsing_ms = _elapsed_ms(
            parsing_started
        )

        logger.info(
            "Governed rules loaded: "
            "type=%s rule_set_id=%s version=%s "
            "rules=%d registry_ms=%d "
            "validation_ms=%d parsing_ms=%d "
            "total_ms=%d",
            rule_type,
            entry.id,
            entry.version,
            len(rules),
            registry_ms,
            validation_ms,
            parsing_ms,
            _elapsed_ms(started),
        )

        return ValidatedRuleSet(
            entry=entry.model_copy(deep=True),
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
        """Load the eligible compliance rule set."""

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
        """Load the eligible risk rule set."""

        return await self.load_rules(
            rule_type="risk",
            jurisdiction=jurisdiction,
            contract_type=contract_type,
            today=today,
        )

    @staticmethod
    def clear_caches() -> None:
        """Explicitly clear process-local parsing caches."""

        clear_registry_cache()

        _parse_verified_content.cache_clear()

        _get_rule_adapter.cache_clear()

    @staticmethod
    def cache_stats() -> dict:
        """Return aggregate cache statistics.

        No manifest contents, rule definitions,
        approver identities or contract data are exposed.
        """

        rule_info = (
            _parse_verified_content.cache_info()
        )

        adapter_info = (
            _get_rule_adapter.cache_info()
        )

        return {
            "registry": registry_cache_stats(),
            "rules": {
                "hits": rule_info.hits,
                "misses": rule_info.misses,
                "max_size": RULE_CACHE_SIZE,
                "current_size": rule_info.currsize,
            },
            "adapters": {
                "hits": adapter_info.hits,
                "misses": adapter_info.misses,
                "max_size": 2,
                "current_size": adapter_info.currsize,
            },
        }
