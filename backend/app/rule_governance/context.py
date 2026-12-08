
"""Trusted identity validation for rule governance."""

from dataclasses import dataclass

from app.core.exceptions import LegalMindError
from app.core.security import Actor
from app.schemas.user import UserResponse
from app.services.auth_service import AuthError, AuthService


class RuleApproverError(LegalMindError):
    """Raised when a rule approver is not authorized."""

    def __init__(
        self,
        message: str = "A currently active senior account is required",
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
    role: str


async def validate_approver(
    actor: Actor,
    auth_service: AuthService,
) -> ApproverContext:
    """
    Verify that the authenticated actor is currently an active senior user.

    Never trust the role claim in the JWT alone. The database record is
    authoritative for the current role and account status.
    """

    if actor.actor_id.startswith("dev-"):
        raise RuleApproverError(
            "Development API keys cannot approve production rule sets"
        )

    if actor.role != "senior":
        raise RuleApproverError(
            "Only senior users can approve production rule sets"
        )

    try:
        user: UserResponse = await auth_service.get_profile(actor.actor_id)
    except AuthError:
        raise RuleApproverError(
            "The rule approver account could not be verified"
        ) from None

    if user.user_id != actor.actor_id:
        raise RuleApproverError("Approver identity verification failed")

    if not user.is_active:
        raise RuleApproverError("Inactive users cannot approve rule sets")

    if user.role != "senior":
        raise RuleApproverError(
            "The approver no longer has the senior role"
        )

    return ApproverContext(
        user_id=user.user_id,
        role=user.role,
    )


async def validate_recorded_approver(
    approved_by: str | None,
    auth_service: AuthService,
) -> ApproverContext:
    """
    Verify the current account associated with manifest approval metadata.

    The manifest must store the approver's database user_id, not a display
    name or manually supplied identity.
    """

    if not approved_by or approved_by.startswith("dev-"):
        raise RuleApproverError(
            "The manifest does not contain a valid database approver ID"
        )

    try:
        user: UserResponse = await auth_service.get_profile(approved_by)
    except AuthError:
        raise RuleApproverError(
            "The recorded rule approver could not be verified"
        ) from None

    if not user.is_active or user.role != "senior":
        raise RuleApproverError(
            "The recorded approver is not currently an active senior user"
        )

    return ApproverContext(
        user_id=user.user_id,
        role=user.role,
    )
