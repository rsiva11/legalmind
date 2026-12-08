from pathlib import Path

import pytest
import yaml

from app.rule_governance.exceptions import (
    RuleRegistryError,
    RuleSetNotFoundError,
)
from app.rule_governance.registry import (
    get_rule_set,
    get_rule_sets_by_type,
    load_registry,
)


def make_entry(
    rule_id: str = "example-compliance",
    rule_type: str = "compliance",
    file: str = "company_policies/example.yaml",
) -> dict:
    return {
        "id": rule_id,
        "name": "Example Rule Set",
        "version": "1.0.0",
        "type": rule_type,
        "file": file,
        "sha256": "a" * 64,
        "jurisdiction": "IN",
        "contract_types": ["service_agreement"],
        "status": "example",
        "production_allowed": False,
        "source": {
            "title": "Example Policy",
            "reference": "EXAMPLE-001",
        },
        "approval": {
            "approved_by": None,
            "approved_on": None,
        },
        "validity": {
            "effective_from": "2026-12-01",
            "effective_until": None,
        },
    }


def write_manifest(
    directory: Path,
    rule_sets: list[dict] | None = None,
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)

    payload = {
        "schema_version": 1,
        "rule_sets": rule_sets or [make_entry()],
    }

    (directory / "manifest.yaml").write_text(
        yaml.safe_dump(payload, sort_keys=False),
        encoding="utf-8",
    )

    return directory


def test_load_valid_registry(tmp_path):
    registry_dir = write_manifest(tmp_path / "rule_registry")

    registry = load_registry(registry_dir)

    assert registry.rule_set_ids == ["example-compliance"]
    assert registry.rule_sets[0].type == "compliance"
    assert registry.rule_sets[0].status == "example"


def test_load_registry_returns_data_directory(tmp_path):
    registry_dir = write_manifest(tmp_path / "data" / "rule_registry")

    registry = load_registry(registry_dir)

    assert Path(registry.data_directory) == registry_dir.parent.resolve()


def test_missing_registry_directory_raises_error(tmp_path):
    with pytest.raises(RuleRegistryError):
        load_registry(tmp_path / "missing")


def test_missing_manifest_raises_error(tmp_path):
    registry_dir = tmp_path / "rule_registry"
    registry_dir.mkdir()

    with pytest.raises(RuleRegistryError):
        load_registry(registry_dir)


def test_invalid_yaml_raises_error(tmp_path):
    registry_dir = tmp_path / "rule_registry"
    registry_dir.mkdir()

    (registry_dir / "manifest.yaml").write_text(
        "schema_version: [invalid",
        encoding="utf-8",
    )

    with pytest.raises(RuleRegistryError):
        load_registry(registry_dir)


def test_non_mapping_manifest_raises_error(tmp_path):
    registry_dir = tmp_path / "rule_registry"
    registry_dir.mkdir()

    (registry_dir / "manifest.yaml").write_text(
        "- item-one\n- item-two",
        encoding="utf-8",
    )

    with pytest.raises(RuleRegistryError):
        load_registry(registry_dir)


def test_duplicate_rule_set_ids_are_rejected(tmp_path):
    first = make_entry()
    second = make_entry(file="risk_rules/another.yaml")

    registry_dir = write_manifest(
        tmp_path / "rule_registry",
        [first, second],
    )

    with pytest.raises(RuleRegistryError):
        load_registry(registry_dir)


def test_duplicate_rule_files_are_rejected(tmp_path):
    first = make_entry()
    second = make_entry(
        rule_id="example-risk",
        rule_type="risk",
    )

    registry_dir = write_manifest(
        tmp_path / "rule_registry",
        [first, second],
    )

    with pytest.raises(RuleRegistryError):
        load_registry(registry_dir)


@pytest.mark.parametrize(
    "unsafe_file",
    [
        "../outside.yaml",
        "company_policies/../outside.yaml",
        "/absolute/path.yaml",
        "C:\\outside.yaml",
        "company_policies\\example.yaml",
        "company_policies/example.json",
    ],
)
def test_unsafe_rule_file_paths_are_rejected(tmp_path, unsafe_file):
    entry = make_entry(file=unsafe_file)
    registry_dir = write_manifest(
        tmp_path / "rule_registry",
        [entry],
    )

    with pytest.raises(RuleRegistryError):
        load_registry(registry_dir)


def test_invalid_checksum_is_rejected(tmp_path):
    entry = make_entry()
    entry["sha256"] = "not-a-checksum"

    registry_dir = write_manifest(
        tmp_path / "rule_registry",
        [entry],
    )

    with pytest.raises(RuleRegistryError):
        load_registry(registry_dir)


def test_invalid_rule_type_is_rejected(tmp_path):
    entry = make_entry()
    entry["type"] = "legal"

    registry_dir = write_manifest(
        tmp_path / "rule_registry",
        [entry],
    )

    with pytest.raises(RuleRegistryError):
        load_registry(registry_dir)


def test_invalid_status_is_rejected(tmp_path):
    entry = make_entry()
    entry["status"] = "pending"

    registry_dir = write_manifest(
        tmp_path / "rule_registry",
        [entry],
    )

    with pytest.raises(RuleRegistryError):
        load_registry(registry_dir)


def test_approved_rule_set_requires_approval_metadata(tmp_path):
    entry = make_entry()
    entry["status"] = "approved"
    entry["production_allowed"] = True

    registry_dir = write_manifest(
        tmp_path / "rule_registry",
        [entry],
    )

    with pytest.raises(RuleRegistryError):
        load_registry(registry_dir)


def test_approved_rule_set_with_metadata_is_accepted(tmp_path):
    entry = make_entry()
    entry["status"] = "approved"
    entry["production_allowed"] = True
    entry["approval"] = {
        "approved_by": "reviewer-001",
        "approved_on": "2026-12-01",
    }

    registry_dir = write_manifest(
        tmp_path / "rule_registry",
        [entry],
    )

    registry = load_registry(registry_dir)

    assert registry.rule_sets[0].status == "approved"


def test_non_approved_rule_set_cannot_allow_production(tmp_path):
    entry = make_entry()
    entry["production_allowed"] = True

    registry_dir = write_manifest(
        tmp_path / "rule_registry",
        [entry],
    )

    with pytest.raises(RuleRegistryError):
        load_registry(registry_dir)


def test_invalid_validity_range_is_rejected(tmp_path):
    entry = make_entry()
    entry["validity"] = {
        "effective_from": "2026-12-10",
        "effective_until": "2026-12-01",
    }

    registry_dir = write_manifest(
        tmp_path / "rule_registry",
        [entry],
    )

    with pytest.raises(RuleRegistryError):
        load_registry(registry_dir)


def test_get_rule_set_returns_registered_entry(tmp_path):
    registry_dir = write_manifest(tmp_path / "rule_registry")

    registry = load_registry(registry_dir)
    entry = get_rule_set(registry, "example-compliance")

    assert entry.id == "example-compliance"


def test_get_unknown_rule_set_raises_error(tmp_path):
    registry_dir = write_manifest(tmp_path / "rule_registry")

    registry = load_registry(registry_dir)

    with pytest.raises(RuleSetNotFoundError):
        get_rule_set(registry, "unknown-rule-set")


def test_filter_rule_sets_by_type(tmp_path):
    entries = [
        make_entry(
            rule_id="example-compliance",
            rule_type="compliance",
        ),
        make_entry(
            rule_id="example-risk",
            rule_type="risk",
            file="risk_rules/example.yaml",
        ),
    ]

    registry_dir = write_manifest(
        tmp_path / "rule_registry",
        entries,
    )

    registry = load_registry(registry_dir)

    compliance = get_rule_sets_by_type(registry, "compliance")
    risk = get_rule_sets_by_type(registry, "risk")

    assert len(compliance) == 1
    assert compliance[0].id == "example-compliance"

    assert len(risk) == 1
    assert risk[0].id == "example-risk"