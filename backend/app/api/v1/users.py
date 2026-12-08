from fastapi import APIRouter, Depends, HTTPException, Path, Query

from app.core.security import Actor, require_role
from app.dependencies import get_auth_service
from app.schemas.user import UserResponse, UserRoleUpdateRequest
from app.services.auth_service import AuthError, AuthService

router = APIRouter()

USER_ID = Path(..., pattern=r"^[a-f0-9]{32}$", description="The 32-char hex user_id")


@router.get("", response_model=list[UserResponse])
async def list_users(
    limit: int = Query(50, ge=1, le=200),
    actor: Actor = Depends(require_role("reviewer", "senior")),
    auth: AuthService = Depends(get_auth_service),
):
    """List registered users, newest first (reviewer/senior only)."""
    return await auth.list_users(limit)


@router.patch("/{user_id}/role", response_model=UserResponse)
async def update_user_role(
    body: UserRoleUpdateRequest,
    user_id: str = USER_ID,
    actor: Actor = Depends(require_role("senior")),
    auth: AuthService = Depends(get_auth_service),
):
    """Update a user's role or active status (senior only)."""
    if user_id == actor.actor_id and body.role != "senior":
        raise HTTPException(status_code=400, detail="Cannot demote your own senior account")
    try:
        return await auth.update_user_role(user_id, body.role, is_active=body.is_active)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from None