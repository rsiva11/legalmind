"""User registration, login, and profile service."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from app.config import get_settings
from app.core.security import create_access_token, hash_password, verify_password
from app.database.repositories.user_repository import UserAlreadyExistsError
from app.models.user import UserRecord
from app.schemas.user import (
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
)
from app.utils.time_utils import utc_now

logger = logging.getLogger(__name__)

_MESSAGES = {
    "email_exists": "An account with this email already exists",
    "invalid_credentials": "Invalid email or password",
    "inactive_user": "This account is inactive",
    "not_found": "User not found",
    "jwt_not_configured": "Authentication is not configured on the server",
}


class AuthError(Exception):
    """Authentication or registration failure with a fixed safe message."""

    def __init__(self, code: str, status: int = 400) -> None:
        super().__init__(_MESSAGES[code])
        self.code = code
        self.status = status
        self.message = _MESSAGES[code]


class UserStore(Protocol):
    async def create(self, doc: dict) -> None: ...
    async def get_by_id(self, user_id: str) -> dict | None: ...
    async def get_by_email(self, email: str) -> dict | None: ...
    async def list_users(self, limit: int = 50) -> list[dict]: ...
    async def update_role(self, user_id: str, role: str, is_active: bool | None = None) -> dict | None: ...
    

class AuthService:
    def __init__(self, store: UserStore, *, now: Callable[[], datetime] = utc_now) -> None:
        self._store = store
        self._now = now

    def _issue_token(self, record: UserRecord) -> TokenResponse:
        settings = get_settings()
        try:
            token = create_access_token(record.user_id, record.role)
        except RuntimeError:
            logger.error("JWT_SECRET_KEY is missing or too short")
            raise AuthError("jwt_not_configured", status=503) from None
        return TokenResponse(
            access_token=token,
            expires_in_minutes=settings.jwt_expire_minutes,
            user=UserResponse.from_record(record),
        )

    async def register(self, request: UserRegisterRequest) -> TokenResponse:
        email = request.email.strip().lower()
        record = UserRecord(
            user_id=uuid.uuid4().hex,
            email=email,
            full_name=request.full_name.strip(),
            role="user",
            password_hash=hash_password(request.password),
            created_at=self._now(),
        )
        try:
            await self._store.create(record.model_dump(mode="json"))
        except UserAlreadyExistsError:
            raise AuthError("email_exists", status=409) from None
        logger.info("User registered id=%s role=%s", record.user_id, record.role)
        return self._issue_token(record)

    async def login(self, request: UserLoginRequest) -> TokenResponse:
        doc = await self._store.get_by_email(request.email)
        if doc is None:
            raise AuthError("invalid_credentials", status=401)
        record = UserRecord.model_validate(doc)
        if not verify_password(request.password, record.password_hash):
            raise AuthError("invalid_credentials", status=401)
        if not record.is_active:
            raise AuthError("inactive_user", status=403)
        logger.info("User logged in id=%s role=%s", record.user_id, record.role)
        return self._issue_token(record)

    async def get_profile(self, user_id: str) -> UserResponse:
        doc = await self._store.get_by_id(user_id)
        if doc is None:
            raise AuthError("not_found", status=404)
        return UserResponse.from_record(UserRecord.model_validate(doc))

    async def list_users(self, limit: int = 50) -> list[UserResponse]:
        docs = await self._store.list_users(limit)
        return [UserResponse.from_record(UserRecord.model_validate(d)) for d in docs]

    async def update_user_role(
        self,
        user_id: str,
        role: str,
        *,
        is_active: bool | None = None,
        ) -> UserResponse:
        updated = await self._store.update_role(user_id, role, is_active=is_active)
        if updated is None:
            raise AuthError("not_found", status=404)
        logger.info("User role updated id=%s role=%s", user_id, role)
        return UserResponse.from_record(UserRecord.model_validate(updated))