
"""Administrator-only user management endpoints."""

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Path,
    Query,
)

from app.core.roles import ADMIN
from app.core.security import Actor, require_role
from app.dependencies import get_auth_service
from app.schemas.user import (
    UserResponse,
    UserRoleUpdateRequest,
)
from app.services.auth_service import (
    AuthError,
    AuthService,
)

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
):
    """List registered accounts for administrators."""

    return await auth.list_users(limit)


@router.patch(
    "/{user_id}/role",
    response_model=UserResponse,
)
async def update_user_role(
    body: UserRoleUpdateRequest,
    user_id: str = USER_ID,
    actor: Actor = Depends(require_role(ADMIN)),
    auth: AuthService = Depends(get_auth_service),
):
    """Update account permissions or activation status."""

    if user_id == actor.actor_id:
        if body.role != ADMIN:
            raise HTTPException(
                status_code=400,
                detail="Cannot demote your own admin account",
            )

        if body.is_active is False:
            raise HTTPException(
                status_code=400,
                detail="Cannot deactivate your own admin account",
            )

    try:
        return await auth.update_user_role(
            user_id,
            body.role,
            is_active=body.is_active,
        )

    except AuthError as exc:
        raise HTTPException(
            status_code=exc.status,
            detail=exc.message,
        ) from None
