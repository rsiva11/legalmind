from fastapi import APIRouter, Depends, HTTPException

from app.core.security import Actor, get_actor
from app.dependencies import get_auth_service
from app.schemas.user import (
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
)
from app.services.auth_service import AuthError, AuthService

router = APIRouter()


@router.post("/register", response_model=TokenResponse, status_code=201)
async def register(
    body: UserRegisterRequest,
    auth: AuthService = Depends(get_auth_service),
):
    """Register a new user account (always assigned the 'user' role) and return a JWT."""
    try:
        return await auth.register(body)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from None


@router.post("/login", response_model=TokenResponse)
async def login(
    body: UserLoginRequest,
    auth: AuthService = Depends(get_auth_service),
):
    """Authenticate with email and password and return a JWT."""
    try:
        return await auth.login(body)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from None


@router.get("/me", response_model=UserResponse)
async def me(
    actor: Actor = Depends(get_actor),
    auth: AuthService = Depends(get_auth_service),
):
    """Return the currently authenticated user's profile (JWT Bearer token required)."""
    if actor.actor_id.startswith("dev-"):
        raise HTTPException(
            status_code=400,
            detail="Development API keys do not have a database user profile; log in via /api/v1/auth/login",
        )
    try:
        return await auth.get_profile(actor.actor_id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from None