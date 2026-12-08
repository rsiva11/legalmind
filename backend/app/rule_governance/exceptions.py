"""Exceptions raised by the rule governance subsystem."""

from app.core.exceptions import LegalMindError


class RuleGovernanceError(LegalMindError):
    """Base exception for rule governance failures."""

    def __init__(
        self,
        message: str = "Rule governance validation failed",
        *,
        code: str = "rule_governance_error",
    ) -> None:
        super().__init__(
            message,
            status_code=503,
            code=code,
        )


class RuleRegistryError(RuleGovernanceError):
    """The rule registry is missing or invalid."""

    def __init__(
        self,
        message: str = "Rule registry is unavailable or invalid",
    ) -> None:
        super().__init__(
            message,
            code="rule_registry_error",
        )


class RuleSetNotFoundError(RuleGovernanceError):
    """A requested rule set is not registered."""

    def __init__(
        self,
        rule_set_id: str,
    ) -> None:
        super().__init__(
            f"Rule set '{rule_set_id}' is not registered",
            code="rule_set_not_found",
        )