"""Authentication request and response controller."""

from fastapi import HTTPException, status

from app.core.security import Actor
from app.schemas.user import (
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
)
from app.services.auth_service import (
    AuthError,
    AuthService,
)


class AuthController:
    """Coordinate authentication operations."""

    def __init__(
        self,
        service: AuthService,
    ) -> None:
        self._service = service

    @staticmethod
    def _translate_error(
        exc: AuthError,
    ) -> HTTPException:
        return HTTPException(
            status_code=exc.status,
            detail=exc.message,
        )

    async def register(
        self,
        body: UserRegisterRequest,
    ) -> TokenResponse:
        """Register a new application user."""

        try:
            return await self._service.register(body)

        except AuthError as exc:
            raise self._translate_error(exc) from None

    async def login(
        self,
        body: UserLoginRequest,
    ) -> TokenResponse:
        """Authenticate an existing application user."""

        try:
            return await self._service.login(body)

        except AuthError as exc:
            raise self._translate_error(exc) from None

    async def get_profile(
        self,
        actor: Actor,
    ) -> UserResponse:
        """Retrieve the authenticated user's profile."""

        if actor.actor_id.startswith("dev-"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Development API keys do not have "
                    "a database user profile; log in via "
                    "/api/v1/auth/login"
                ),
            )

        try:
            return await self._service.get_profile(
                actor.actor_id,
            )

        except AuthError as exc:
            raise self._translate_error(exc) from None