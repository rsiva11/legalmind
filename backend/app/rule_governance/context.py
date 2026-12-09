
"""Trusted identity validation for rule governance."""

from dataclasses import dataclass

from app.core.exceptions import LegalMindError
from app.core.roles import ADMIN, Role
from app.core.security import Actor
from app.schemas.user import UserResponse
from app.services.auth_service import AuthError, AuthService


class RuleApproverError(LegalMindError):
    """Raised when a rule approver is not authorized."""

    def __init__(
        self,
        message: str = (
            "A currently active administrator is required"
        ),
    ) -> None:
        super().__init__(
            message,
            status_code=403,
            code="rule_approver_not_authorized",
        )


@dataclass(frozen=True)
class ApproverContext:
    """Verified identity of a rule approver."""

    user_id: str
    role: Role


async def _verify_admin(
    user_id: str,
    auth_service: AuthService,
) -> ApproverContext:
    """Verify administrator identity against the database."""

    if not user_id or user_id.startswith("dev-"):
        raise RuleApproverError(
            "A valid database administrator ID is required"
        )

    try:
        user: UserResponse = (
            await auth_service.get_profile(user_id)
        )

    except AuthError:
        raise RuleApproverError(
            "The rule approver account could not be verified"
        ) from None

    if user.user_id != user_id:
        raise RuleApproverError(
            "Approver identity verification failed"
        )

    if not user.is_active:
        raise RuleApproverError(
            "Inactive users cannot approve rule sets"
        )

    if user.role != ADMIN:
        raise RuleApproverError(
            "The approver does not have administrator permissions"
        )

    return ApproverContext(
        user_id=user.user_id,
        role=user.role,
    )


async def validate_approver(
    actor: Actor,
    auth_service: AuthService,
) -> ApproverContext:
    """Verify a currently authenticated administrator."""

    if actor.actor_id.startswith("dev-"):
        raise RuleApproverError(
            "Development API keys cannot approve production rule sets"
        )

    if actor.role != ADMIN:
        raise RuleApproverError(
            "Only administrators can approve production rule sets"
        )

    return await _verify_admin(
        actor.actor_id,
        auth_service,
    )


async def validate_recorded_approver(
    approved_by: str | None,
    auth_service: AuthService,
) -> ApproverContext:
    """Verify the database identity recorded in approval metadata."""

    if not approved_by:
        raise RuleApproverError(
            "The manifest does not contain a valid database approver ID"
        )

    return await _verify_admin(
        approved_by,
        auth_service,
    )
