"""User authentication and account management service."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from app.config import get_settings
from app.core.roles import ADMIN, USER
from app.core.security import (
    create_access_token,
    hash_password,
    verify_password,
)
from app.database.repositories.user_repository import (
    UserAlreadyExistsError,
)
from app.models.user import UserRecord
from app.schemas.user import (
    TokenResponse,
    UserLoginRequest,
    AdminUserCreateRequest,
    UserResponse,
)
from app.utils.time_utils import utc_now

logger = logging.getLogger(__name__)


_MESSAGES = {
    "email_exists": (
        "An account with this email already exists"
    ),
    "invalid_credentials": "Invalid email or password",
    "inactive_user": "This account is inactive",
    "not_found": "User not found",
    "jwt_not_configured": (
        "Authentication is not configured on the server"
    ),
    "self_demotion": (
        "Cannot demote your own admin account"
    ),
    "self_deactivation": (
        "Cannot deactivate your own admin account"
    ),
    "invalid_role": "Unsupported user role",
    "self_delete": "You cannot delete your own administrator account",
    "self_reset": "Use another administrator to reset your password",
}


class AuthError(Exception):
    """Authentication failure with a fixed safe message."""

    def __init__(
        self,
        code: str,
        status: int = 400,
    ) -> None:
        message = _MESSAGES[code]

        super().__init__(message)

        self.code = code
        self.status = status
        self.message = message


class UserStore(Protocol):
    """Required user persistence interface."""

    async def create(
        self,
        doc: dict,
    ) -> None: ...

    async def get_by_id(
        self,
        user_id: str,
    ) -> dict | None: ...

    async def get_by_email(
        self,
        email: str,
    ) -> dict | None: ...

    async def list_users(
        self,
        limit: int = 50,
    ) -> list[dict]: ...

    async def update_role(
        self,
        user_id: str,
        role: str,
        is_active: bool | None = None,
    ) -> dict | None: ...


    async def reset_password(self, user_id: str, password_hash: str) -> bool: ...

    async def delete_user(self, user_id: str) -> bool: ...


class AuthService:
    """Authentication and account business logic."""

    def __init__(
        self,
        store: UserStore,
        *,
        now: Callable[[], datetime] = utc_now,
    ) -> None:
        self._store = store
        self._now = now

    def _issue_token(
        self,
        record: UserRecord,
    ) -> TokenResponse:
        settings = get_settings()

        try:
            token = create_access_token(
                record.user_id,
                record.role,
                session_version=record.session_version,
            )

        except RuntimeError:
            logger.error(
                "JWT_SECRET_KEY is missing or too short",
            )

            raise AuthError(
                "jwt_not_configured",
                status=503,
            ) from None

        return TokenResponse(
            access_token=token,
            expires_in_minutes=settings.jwt_expire_minutes,
            user=UserResponse.from_record(record),
        )

    async def create_user(self, request: AdminUserCreateRequest) -> UserResponse:
        """Provision a user without issuing a session for the new account."""
        record = UserRecord(
            user_id=uuid.uuid4().hex,
            email=request.email,
            full_name=request.full_name,
            role=request.role,
            password_hash=hash_password(request.password),
            created_at=self._now(),
        )
        try:
            await self._store.create(record.model_dump(mode="json"))
        except UserAlreadyExistsError:
            raise AuthError("email_exists", status=409) from None
        logger.info("User provisioned id=%s role=%s", record.user_id, record.role)
        return UserResponse.from_record(record)

    async def reset_password(
        self, *, administrator_id: str, user_id: str, password: str
    ) -> None:
        if administrator_id == user_id:
            raise AuthError("self_reset", status=400)
        if not await self._store.reset_password(user_id, hash_password(password)):
            raise AuthError("not_found", status=404)
        logger.info("Password reset administrator=%s target=%s", administrator_id, user_id)

    async def delete_user(self, *, administrator_id: str, user_id: str) -> None:
        if administrator_id == user_id:
            raise AuthError("self_delete", status=400)
        if not await self._store.delete_user(user_id):
            raise AuthError("not_found", status=404)
        logger.info("Account deleted administrator=%s target=%s", administrator_id, user_id)

    async def login(
        self,
        request: UserLoginRequest,
    ) -> TokenResponse:
        """Validate credentials and account status."""

        email = request.email.strip().lower()

        doc = await self._store.get_by_email(email)

        if doc is None:
            raise AuthError(
                "invalid_credentials",
                status=401,
            )

        record = UserRecord.model_validate(doc)

        if not verify_password(
            request.password,
            record.password_hash,
        ):
            raise AuthError(
                "invalid_credentials",
                status=401,
            )

        if not record.is_active:
            raise AuthError(
                "inactive_user",
                status=403,
            )

        token_response = self._issue_token(record)

        logger.info(
            "User logged in id=%s role=%s",
            record.user_id,
            record.role,
        )

        return token_response

    async def get_profile(
        self,
        user_id: str,
    ) -> UserResponse:
        """Retrieve the public account representation."""

        doc = await self._store.get_by_id(user_id)

        if doc is None:
            raise AuthError(
                "not_found",
                status=404,
            )

        return UserResponse.from_record(
            UserRecord.model_validate(doc),
        )

    async def list_users(
        self,
        limit: int = 50,
    ) -> list[UserResponse]:
        """Retrieve registered application users."""

        docs = await self._store.list_users(limit)

        return [
            UserResponse.from_record(
                UserRecord.model_validate(doc),
            )
            for doc in docs
        ]

    async def update_user_role(
        self,
        user_id: str,
        role: str,
        *,
        is_active: bool | None = None,
    ) -> UserResponse:
        """Persist an account permission update."""

        if role not in (ADMIN, USER):
            raise AuthError(
                "invalid_role",
                status=400,
            )

        updated = await self._store.update_role(
            user_id,
            role,
            is_active=is_active,
        )

        if updated is None:
            raise AuthError(
                "not_found",
                status=404,
            )

        logger.info(
            "User role updated id=%s role=%s",
            user_id,
            role,
        )

        return UserResponse.from_record(
            UserRecord.model_validate(updated),
        )

    async def manage_user_role(
        self,
        *,
        administrator_id: str,
        user_id: str,
        role: str,
        is_active: bool | None = None,
    ) -> UserResponse:
        """Apply account management business rules.

        The caller must authenticate and authorize the
        administrator before invoking this operation.
        """

        if administrator_id == user_id:
            if role != ADMIN:
                raise AuthError(
                    "self_demotion",
                    status=400,
                )

            if is_active is False:
                raise AuthError(
                    "self_deactivation",
                    status=400,
                )

        return await self.update_user_role(
            user_id,
            role,
            is_active=is_active,
        )