"""Administrative user management controller."""

from fastapi import HTTPException

from app.core.security import Actor
from app.schemas.user import (
    AdminUserCreateRequest,
    PasswordResetRequest,
    UserResponse,
    UserRoleUpdateRequest,
)
from app.services.auth_service import (
    AuthError,
    AuthService,
)


class UserController:
    """Coordinate authorized user management operations."""

    def __init__(
        self,
        service: AuthService,
    ) -> None:
        self._service = service

    async def list_users(
        self,
        limit: int,
    ) -> list[UserResponse]:
        """Retrieve registered users."""

        try:
            return await self._service.list_users(limit)

        except AuthError as exc:
            raise HTTPException(
                status_code=exc.status,
                detail=exc.message,
            ) from None

    async def update_role(
        self,
        *,
        actor: Actor,
        user_id: str,
        body: UserRoleUpdateRequest,
    ) -> UserResponse:
        """Coordinate an administrative permission update."""

        try:
            return await self._service.manage_user_role(
                administrator_id=actor.actor_id,
                user_id=user_id,
                role=body.role,
                is_active=body.is_active,
            )

        except AuthError as exc:
            raise HTTPException(
                status_code=exc.status,
                detail=exc.message,
            ) from None
    async def create_user(self, actor: Actor, body: AdminUserCreateRequest) -> UserResponse:
        try:
            return await self._service.create_user(body)
        except AuthError as exc:
            raise HTTPException(status_code=exc.status, detail=exc.message) from None

    async def reset_password(self, actor: Actor, user_id: str, body: PasswordResetRequest) -> None:
        try:
            await self._service.reset_password(
                administrator_id=actor.actor_id, user_id=user_id, password=body.password
            )
        except AuthError as exc:
            raise HTTPException(status_code=exc.status, detail=exc.message) from None

    async def delete_user(self, actor: Actor, user_id: str) -> None:
        try:
            await self._service.delete_user(administrator_id=actor.actor_id, user_id=user_id)
        except AuthError as exc:
            raise HTTPException(status_code=exc.status, detail=exc.message) from None
