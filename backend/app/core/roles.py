
"""Centralized role definitions and authorization policy."""

from typing import Final, Literal

Role = Literal["user", "admin"]

USER: Final[Role] = "user"
ADMIN: Final[Role] = "admin"

VALID_ROLES: Final[frozenset[str]] = frozenset({
    USER,
    ADMIN,
})

LEGACY_ADMIN_ROLES: Final[frozenset[str]] = frozenset({
    "reviewer",
    "senior",
})


def is_admin(role: str) -> bool:
    """Return whether the role grants administrative access."""
    return role == ADMIN


def is_valid_role(role: str) -> bool:
    """Validate a current application role."""
    return role in VALID_ROLES
