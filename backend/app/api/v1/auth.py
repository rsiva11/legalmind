"""Authentication API route definitions."""

from fastapi import APIRouter, Depends, status

from app.controllers.auth_controller import AuthController
from app.core.security import Actor, get_actor
from app.dependencies import get_auth_service
from app.schemas.user import (
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
)
from app.services.auth_service import AuthService

router = APIRouter()


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register(
    body: UserRegisterRequest,
    auth: AuthService = Depends(get_auth_service),
) -> TokenResponse:
    """Register a new user account."""

    return await AuthController(auth).register(body)


@router.post(
    "/login",
    response_model=TokenResponse,
)
async def login(
    body: UserLoginRequest,
    auth: AuthService = Depends(get_auth_service),
) -> TokenResponse:
    """Authenticate and return an access token."""

    return await AuthController(auth).login(body)


@router.get(
    "/me",
    response_model=UserResponse,
)
async def me(
    actor: Actor = Depends(get_actor),
    auth: AuthService = Depends(get_auth_service),
) -> UserResponse:
    """Return the authenticated user's profile."""

    return await AuthController(auth).get_profile(actor)