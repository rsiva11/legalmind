
import hashlib
from datetime import date

import pytest

import app.rule_governance.service as service_module
from app.rule_governance.validator import RuleValidationError
from app.rule_governance.schemas import (
    LoadedRuleRegistry,
    RuleSetEntry,
)


TODAY = date(2026, 12, 7)


def make_entry(
    *,
    rule_id="test-compliance",
    rule_type="compliance",
    jurisdiction="IN",
    contract_types=None,
    filename="rules.yaml",
    content=None,
):
    if contract_types is None:
        contract_types = ["service_agreement"]

    if content is None:
        content = b"""\
- id: TEST-001
  name: Payment terms must be stated
  source: Test policy
  check: field_present
  field: payment_terms
  severity: medium
"""

    return RuleSetEntry(
        id=rule_id,
        name=f"Test {rule_type} rules",
        version="1.0.0",
        type=rule_type,
        file=filename,
        sha256=hashlib.sha256(content).hexdigest(),
        jurisdiction=jurisdiction,
        contract_types=contract_types,
        status="example",
        production_allowed=False,
        source={
            "title": "Test policy",
            "reference": "TEST-001",
        },
        approval={
            "approved_by": None,
            "approved_on": None,
        },
        validity={
            "effective_from": date(2026, 1, 1),
            "effective_until": None,
        },
    )


def prepare_service(
    monkeypatch,
    tmp_path,
    entries,
    contents,
):
    for filename, content in contents.items():
        path = tmp_path / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    registry = LoadedRuleRegistry(
        data_directory=str(tmp_path),
        rule_sets=entries,
    )

    monkeypatch.setattr(
        service_module,
        "load_registry",
        lambda registry_dir: registry,
    )

    async def fake_validate(
        registry,
        entry,
        *,
        app_env,
        auth_service=None,
        today=None,
    ):
        return registry.path_of(entry)

    monkeypatch.setattr(
        service_module,
        "validate_rule_set_for_use",
        fake_validate,
    )

    return service_module.RuleGovernanceService(
        registry_dir=str(tmp_path),
        app_env="development",
    )


def test_load_compliance_rules_selects_matching_rule_set(
    monkeypatch,
    tmp_path,
):
    import asyncio

    content = b"""\
- id: TEST-001
  name: Payment terms must be stated
  source: Test policy
  check: field_present
  field: payment_terms
  severity: medium
"""

    entry = make_entry(content=content)

    service = prepare_service(
        monkeypatch,
        tmp_path,
        [entry],
        {"rules.yaml": content},
    )

    result = asyncio.run(
        service.load_compliance_rules(
            jurisdiction="IN",
            contract_type="service_agreement",
            today=TODAY,
        )
    )

    assert result.entry.id == "test-compliance"
    assert result.rule_set_id == "test-compliance"
    assert result.version == "1.0.0"
    assert result.sha256 == entry.sha256
    assert len(result.rules) == 1
    assert result.rules[0].id == "TEST-001"


def test_load_risk_rules_validates_risk_specific_fields(
    monkeypatch,
    tmp_path,
):
    import asyncio

    content = b"""\
- id: RISK-001
  name: Long payment period
  category: financial
  source: Test risk criteria
  check: duration_at_most
  field: payment_terms
  value:
    amount: 60
    unit: days
  points: 20
  severity: medium
"""

    entry = make_entry(
        rule_id="test-risk",
        rule_type="risk",
        filename="risk.yaml",
        content=content,
    )

    service = prepare_service(
        monkeypatch,
        tmp_path,
        [entry],
        {"risk.yaml": content},
    )

    result = asyncio.run(
        service.load_risk_rules(
            jurisdiction="IN",
            contract_type="service_agreement",
            today=TODAY,
        )
    )

    assert result.entry.id == "test-risk"
    assert len(result.rules) == 1
    assert result.rules[0].id == "RISK-001"
    assert result.rules[0].category == "financial"
    assert result.rules[0].points == 20


def test_no_matching_rule_set_is_rejected(
    monkeypatch,
    tmp_path,
):
    import asyncio

    content = b"""\
- id: TEST-001
  name: Payment terms must be stated
  check: field_present
  field: payment_terms
  severity: medium
"""

    entry = make_entry(content=content)

    service = prepare_service(
        monkeypatch,
        tmp_path,
        [entry],
        {"rules.yaml": content},
    )

    with pytest.raises(RuleValidationError):
        asyncio.run(
            service.load_compliance_rules(
                jurisdiction="US",
                contract_type="service_agreement",
                today=TODAY,
            )
        )


def test_ambiguous_matching_rule_sets_are_rejected(
    monkeypatch,
    tmp_path,
):
    import asyncio

    content = b"""\
- id: TEST-001
  name: Payment terms must be stated
  check: field_present
  field: payment_terms
  severity: medium
"""

    first = make_entry(
        rule_id="compliance-one",
        filename="one.yaml",
        content=content,
    )
    second = make_entry(
        rule_id="compliance-two",
        filename="two.yaml",
        content=content,
    )

    service = prepare_service(
        monkeypatch,
        tmp_path,
        [first, second],
        {
            "one.yaml": content,
            "two.yaml": content,
        },
    )

    with pytest.raises(RuleValidationError):
        asyncio.run(
            service.load_compliance_rules(
                jurisdiction="IN",
                contract_type="service_agreement",
                today=TODAY,
            )
        )


def test_checksum_mismatch_is_rejected(
    monkeypatch,
    tmp_path,
):
    import asyncio

    content = b"""\
- id: TEST-001
  name: Payment terms must be stated
  check: field_present
  field: payment_terms
  severity: medium
"""

    entry = make_entry(content=content)

    # Change the file after the registry checksum was calculated.
    changed_content = content + b"\n# modified after registration\n"

    service = prepare_service(
        monkeypatch,
        tmp_path,
        [entry],
        {"rules.yaml": changed_content},
    )

    with pytest.raises(RuleValidationError):
        asyncio.run(
            service.load_compliance_rules(
                jurisdiction="IN",
                contract_type="service_agreement",
                today=TODAY,
            )
        )
