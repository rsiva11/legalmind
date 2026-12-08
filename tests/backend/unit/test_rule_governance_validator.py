
"""Tests for rule governance validation."""

import asyncio
import hashlib
from datetime import date
from pathlib import Path

import pytest

import app.rule_governance.validator as validator
from app.rule_governance.schemas import (
    LoadedRuleRegistry,
    RuleApproval,
    RuleSetEntry,
    RuleSource,
    RuleValidity,
)
from app.rule_governance.validator import (
    RuleValidationError,
    resolve_rule_file,
    validate_rule_file,
    validate_rule_set_for_use,
)


TODAY = date(2026, 12, 7)
RULE_CONTENT = "rules:\n  - id: test-rule\n    description: Test rule\n"


def build_registry(
    tmp_path: Path,
    *,
    status: str = "example",
    production_allowed: bool = False,
    approved_by: str | None = None,
    approved_on: date | None = None,
    effective_from: date = date(2026, 1, 1),
    effective_until: date | None = None,
    file_content: str = RULE_CONTENT,
):
    """Create a real temporary rule file and matching registry entry."""

    rules_dir = tmp_path / "risk_rules"
    rules_dir.mkdir(exist_ok=True)

    rule_file = rules_dir / "test_rules.yaml"
    rule_file.write_text(file_content, encoding="utf-8")

    digest = hashlib.sha256(
        rule_file.read_bytes()
    ).hexdigest()

    entry = RuleSetEntry(
        id="test-risk-rules",
        name="Test Risk Rules",
        version="1.0.0",
        type="risk",
        file="risk_rules/test_rules.yaml",
        sha256=digest,
        jurisdiction="IN",
        contract_types=["service_agreement"],
        status=status,
        production_allowed=production_allowed,
        source=RuleSource(
            title="Test Rules Source",
            reference="Internal test source",
        ),
        approval=RuleApproval(
            approved_by=approved_by,
            approved_on=approved_on,
        ),
        validity=RuleValidity(
            effective_from=effective_from,
            effective_until=effective_until,
        ),
    )

    registry = LoadedRuleRegistry(
        data_directory=str(tmp_path),
        rule_sets=[entry],
    )

    return registry, entry, rule_file


def expect_validation_error(callable_, expected_code: str):
    """Assert a RuleValidationError with the expected error code."""

    with pytest.raises(RuleValidationError) as exc_info:
        callable_()

    assert exc_info.value.code == expected_code


def test_resolve_rule_file_returns_registered_file(tmp_path):
    registry, entry, rule_file = build_registry(tmp_path)

    result = resolve_rule_file(registry, entry)

    assert result == rule_file.resolve()
    assert result.is_file()


def test_validate_rule_file_accepts_matching_sha256(tmp_path):
    registry, entry, rule_file = build_registry(tmp_path)

    result = validate_rule_file(registry, entry)

    assert result == rule_file.resolve()


def test_validate_rule_file_rejects_checksum_mismatch(tmp_path):
    registry, entry, _ = build_registry(tmp_path)

    entry.sha256 = "0" * 64

    expect_validation_error(
        lambda: validate_rule_file(registry, entry),
        "rule_file_checksum_mismatch",
    )


def test_resolve_rule_file_rejects_unregistered_entry(tmp_path):
    registry, entry, _ = build_registry(tmp_path)

    unregistered_entry = entry.model_copy(
        update={"id": "another-rule-set"}
    )

    expect_validation_error(
        lambda: resolve_rule_file(registry, unregistered_entry),
        "rule_set_not_registered",
    )


def test_resolve_rule_file_rejects_missing_file(tmp_path):
    registry, entry, _ = build_registry(tmp_path)

    (tmp_path / "risk_rules" / "test_rules.yaml").unlink()

    expect_validation_error(
        lambda: resolve_rule_file(registry, entry),
        "unsafe_rule_file_path",
    )


def test_resolve_rule_file_rejects_symlink(tmp_path):
    registry, entry, rule_file = build_registry(tmp_path)

    target = tmp_path / "outside.yaml"
    target.write_text(RULE_CONTENT, encoding="utf-8")

    rule_file.unlink()

    try:
        rule_file.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is unavailable on this system")

    expect_validation_error(
        lambda: resolve_rule_file(registry, entry),
        "rule_file_symlink",
    )


def test_validate_rule_set_rejects_revoked_rules(tmp_path):
    registry, entry, _ = build_registry(
        tmp_path,
        status="revoked",
    )

    expect_validation_error(
        lambda: asyncio.run(
            validate_rule_set_for_use(
                registry,
                entry,
                app_env="development",
                today=TODAY,
            )
        ),
        "rule_set_unavailable",
    )


def test_validate_rule_set_rejects_expired_rules(tmp_path):
    registry, entry, _ = build_registry(
        tmp_path,
        status="expired",
    )

    expect_validation_error(
        lambda: asyncio.run(
            validate_rule_set_for_use(
                registry,
                entry,
                app_env="development",
                today=TODAY,
            )
        ),
        "rule_set_unavailable",
    )


def test_validate_rule_set_rejects_future_effective_date(tmp_path):
    registry, entry, _ = build_registry(
        tmp_path,
        effective_from=date(2027, 1, 1),
    )

    expect_validation_error(
        lambda: asyncio.run(
            validate_rule_set_for_use(
                registry,
                entry,
                app_env="development",
                today=TODAY,
            )
        ),
        "rule_set_not_effective",
    )


def test_validate_rule_set_rejects_past_validity_period(tmp_path):
    registry, entry, _ = build_registry(
        tmp_path,
        effective_until=date(2026, 12, 1),
    )

    expect_validation_error(
        lambda: asyncio.run(
            validate_rule_set_for_use(
                registry,
                entry,
                app_env="development",
                today=TODAY,
            )
        ),
        "rule_set_expired",
    )


def test_production_rejects_unapproved_rule_set(tmp_path):
    registry, entry, _ = build_registry(
        tmp_path,
        status="under_review",
        production_allowed=False,
    )

    expect_validation_error(
        lambda: asyncio.run(
            validate_rule_set_for_use(
                registry,
                entry,
                app_env="production",
                auth_service=object(),
                today=TODAY,
            )
        ),
        "rule_set_not_production_approved",
    )


def test_production_requires_auth_service(tmp_path):
    registry, entry, _ = build_registry(
        tmp_path,
        status="approved",
        production_allowed=True,
        approved_by="senior-123",
        approved_on=date(2026, 12, 1),
    )

    expect_validation_error(
        lambda: asyncio.run(
            validate_rule_set_for_use(
                registry,
                entry,
                app_env="production",
                auth_service=None,
                today=TODAY,
            )
        ),
        "rule_approver_verification_unavailable",
    )


def test_approved_production_rule_set_passes(tmp_path, monkeypatch):
    registry, entry, rule_file = build_registry(
        tmp_path,
        status="approved",
        production_allowed=True,
        approved_by="senior-123",
        approved_on=date(2026, 12, 1),
    )

    calls = []

    async def fake_validate_recorded_approver(approved_by, auth_service):
        calls.append((approved_by, auth_service))

    monkeypatch.setattr(
        validator,
        "validate_recorded_approver",
        fake_validate_recorded_approver,
    )

    auth_service = object()

    result = asyncio.run(
        validate_rule_set_for_use(
            registry,
            entry,
            app_env="production",
            auth_service=auth_service,
            today=TODAY,
        )
    )

    assert result == rule_file.resolve()
    assert calls == [("senior-123", auth_service)]


def test_development_allows_example_rule_set_without_auth(tmp_path):
    registry, entry, rule_file = build_registry(
        tmp_path,
        status="example",
        production_allowed=False,
    )

    result = asyncio.run(
        validate_rule_set_for_use(
            registry,
            entry,
            app_env="development",
            auth_service=None,
            today=TODAY,
        )
    )

    assert result == rule_file.resolve()


def test_testing_environment_allows_example_rule_set_without_auth(tmp_path):
    registry, entry, rule_file = build_registry(
        tmp_path,
        status="example",
        production_allowed=False,
    )

    result = asyncio.run(
        validate_rule_set_for_use(
            registry,
            entry,
            app_env="testing",
            auth_service=None,
            today=TODAY,
        )
    )

    assert result == rule_file.resolve()
