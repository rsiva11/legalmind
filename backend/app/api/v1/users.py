"""Administrator-only user management routes."""

from fastapi import (
    APIRouter,
    Depends,
    Path,
    Query,
)

from app.controllers.user_controller import UserController
from app.core.roles import ADMIN
from app.core.security import Actor, require_role
from app.dependencies import get_auth_service
from app.schemas.user import (
    UserResponse,
    UserRoleUpdateRequest,
)
from app.services.auth_service import AuthService

router = APIRouter()

USER_ID = Path(
    ...,
    pattern=r"^[a-f0-9]{32}$",
    description="The 32-character hexadecimal user ID",
)


@router.get(
    "",
    response_model=list[UserResponse],
)
async def list_users(
    limit: int = Query(50, ge=1, le=200),
    actor: Actor = Depends(require_role(ADMIN)),
    auth: AuthService = Depends(get_auth_service),
) -> list[UserResponse]:
    """List registered accounts for administrators."""

    return await UserController(auth).list_users(
        limit,
    )


@router.patch(
    "/{user_id}/role",
    response_model=UserResponse,
)
async def update_user_role(
    body: UserRoleUpdateRequest,
    user_id: str = USER_ID,
    actor: Actor = Depends(require_role(ADMIN)),
    auth: AuthService = Depends(get_auth_service),
) -> UserResponse:
    """Update account permissions or activation status."""

    return await UserController(auth).update_role(
        actor=actor,
        user_id=user_id,
        body=body,
    )