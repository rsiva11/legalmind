
"""Rule-set integrity and production eligibility validation."""

from __future__ import annotations

import asyncio
import hashlib
import hmac

from datetime import date
from pathlib import Path, PurePosixPath

from app.core.exceptions import LegalMindError
from app.rule_governance.context import (
    validate_recorded_approver,
)
from app.rule_governance.schemas import (
    LoadedRuleRegistry,
    RuleSetEntry,
)
from app.services.auth_service import AuthService


DEVELOPMENT_ENVIRONMENTS = frozenset({
    "development",
    "testing",
    "test",
})

HASH_CHUNK_SIZE = 1024 * 1024


class RuleValidationError(LegalMindError):
    """A rule set failed governance or integrity validation."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "rule_validation_error",
    ) -> None:

        super().__init__(
            message,
            status_code=503,
            code=code,
        )


def _registered_entry(
    registry: LoadedRuleRegistry,
    entry: RuleSetEntry,
) -> None:
    """Confirm that an entry belongs to the registry snapshot."""

    registered = registry.get(
        entry.id
    )

    if registered is None or registered != entry:
        raise RuleValidationError(
            "The rule set is not registered "
            "in the loaded registry",
            code="rule_set_not_registered",
        )


def resolve_rule_file(
    registry: LoadedRuleRegistry,
    entry: RuleSetEntry,
) -> Path:
    """Safely resolve a registered rule file."""

    _registered_entry(
        registry,
        entry,
    )

    try:
        root = Path(
            registry.data_directory
        ).resolve(strict=True)

    except OSError:
        raise RuleValidationError(
            "Rule data directory is unavailable",
            code="rule_data_directory_unavailable",
        ) from None

    if not root.is_dir():
        raise RuleValidationError(
            "Rule data directory is unavailable"
        )

    relative = PurePosixPath(
        entry.file
    )

    if (
        relative.is_absolute()
        or not relative.parts
        or any(
            part in {"", ".", ".."}
            for part in relative.parts
        )
    ):
        raise RuleValidationError(
            "Unsafe rule file path",
            code="unsafe_rule_file_path",
        )

    candidate = root

    for part in relative.parts:
        candidate = candidate / part

        if candidate.is_symlink():
            raise RuleValidationError(
                "Rule files cannot be accessed "
                "through symbolic links",
                code="rule_file_symlink",
            )

    try:
        resolved = candidate.resolve(
            strict=True
        )

        resolved.relative_to(root)

    except (
        OSError,
        ValueError,
    ):
        raise RuleValidationError(
            "Rule file is missing or resolves "
            "outside the data directory",
            code="unsafe_rule_file_path",
        ) from None

    if not resolved.is_file():
        raise RuleValidationError(
            "Registered rule path does not "
            "point to a file"
        )

    if resolved.suffix.lower() not in {
        ".yaml",
        ".yml",
    }:
        raise RuleValidationError(
            "Rule file must be YAML"
        )

    return resolved


def validate_rule_file(
    registry: LoadedRuleRegistry,
    entry: RuleSetEntry,
) -> Path:
    """Verify current rule-file contents against SHA-256.

    Integrity decisions are deliberately not cached.
    """

    path = resolve_rule_file(
        registry,
        entry,
    )

    try:
        digest = hashlib.sha256()

        with path.open("rb") as file:
            for chunk in iter(
                lambda: file.read(HASH_CHUNK_SIZE),
                b"",
            ):
                digest.update(chunk)

    except OSError:
        raise RuleValidationError(
            "Registered rule file could not be read",
            code="rule_file_unreadable",
        ) from None

    if not hmac.compare_digest(
        digest.hexdigest(),
        entry.sha256,
    ):
        raise RuleValidationError(
            f"SHA-256 verification failed "
            f"for rule set '{entry.id}'",
            code="rule_file_checksum_mismatch",
        )

    return path


async def validate_rule_set_for_use(
    registry: LoadedRuleRegistry,
    entry: RuleSetEntry,
    *,
    app_env: str,
    auth_service: AuthService | None = None,
    today: date | None = None,
) -> Path:
    """Validate rule eligibility for the current execution.

    No approval, expiry, authorization or checksum
    decision is reused from an earlier analysis.
    """

    _registered_entry(
        registry,
        entry,
    )

    current_date = today or date.today()

    environment = (
        app_env.strip().lower()
    )

    if entry.status in {
        "expired",
        "revoked",
        "under_review",
    }:
        raise RuleValidationError(
            f"Rule set '{entry.id}' is {entry.status}",
            code="rule_set_unavailable",
        )

    if current_date < entry.validity.effective_from:
        raise RuleValidationError(
            f"Rule set '{entry.id}' "
            "is not yet effective",
            code="rule_set_not_effective",
        )

    if (
        entry.validity.effective_until is not None
        and current_date > entry.validity.effective_until
    ):
        raise RuleValidationError(
            f"Rule set '{entry.id}' "
            "has passed its validity period",
            code="rule_set_expired",
        )

    if environment not in DEVELOPMENT_ENVIRONMENTS:

        if (
            entry.status != "approved"
            or not entry.production_allowed
        ):
            raise RuleValidationError(
                f"Rule set '{entry.id}' "
                "is not approved for production",
                code="rule_set_not_production_approved",
            )

        if auth_service is None:
            raise RuleValidationError(
                "Authentication service is required "
                "to verify the rule approver",
                code=(
                    "rule_approver_verification_unavailable"
                ),
            )

        # Revalidate the approver's current identity,
        # eligibility and authorization on every load.
        await validate_recorded_approver(
            entry.approval.approved_by,
            auth_service,
        )

    # Filesystem traversal, reading and hashing must
    # not block the asynchronous workflow event loop.
    return await asyncio.to_thread(
        validate_rule_file,
        registry,
        entry,
    )
