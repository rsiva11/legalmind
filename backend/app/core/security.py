
"""Authentication and role-based access control."""

import logging
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, Security
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer,
)
from pydantic import BaseModel

from app.config import get_settings
from app.core.roles import ADMIN, USER, Role, VALID_ROLES

logger = logging.getLogger(__name__)

MIN_KEY_LENGTH = 16
MIN_JWT_SECRET_LENGTH = 32

bearer_scheme = HTTPBearer(
    auto_error=False,
    description="JWT Bearer token from /api/v1/auth/login",
)


class Actor(BaseModel):
    actor_id: str
    role: Role
    session_version: int = 0


def hash_password(password: str) -> str:
    """Hash a password using bcrypt."""
    raw = password.encode("utf-8")[:72]

    return bcrypt.hashpw(
        raw,
        bcrypt.gensalt(),
    ).decode("utf-8")


def verify_password(
    password: str,
    password_hash: str,
) -> bool:
    """Verify a stored bcrypt password."""
    try:
        raw = password.encode("utf-8")[:72]

        return bcrypt.checkpw(
            raw,
            password_hash.encode("utf-8"),
        )
    except (ValueError, TypeError):
        return False


def _jwt_secret() -> str:
    secret = get_settings().jwt_secret_key.strip()

    if len(secret) < MIN_JWT_SECRET_LENGTH:
        raise RuntimeError(
            "JWT_SECRET_KEY must contain at least "
            f"{MIN_JWT_SECRET_LENGTH} characters"
        )

    return secret


def create_access_token(
    user_id: str,
    role: Role,
    *,
    expires_minutes: int | None = None,
    session_version: int = 0,
) -> str:
    """Create a signed access token for a valid role."""

    if role not in VALID_ROLES:
        raise ValueError("Invalid user role")

    if not user_id:
        raise ValueError("User ID is required")

    settings = get_settings()

    minutes = (
        expires_minutes
        if expires_minutes is not None
        else settings.jwt_expire_minutes
    )

    now = datetime.now(timezone.utc)

    payload = {
        "sub": user_id,
        "role": role,
        "sv": session_version,
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
    }

    return jwt.encode(
        payload,
        _jwt_secret(),
        algorithm=settings.jwt_algorithm,
    )


def decode_access_token(token: str) -> Actor | None:
    """Validate the token signature, claims and role."""

    settings = get_settings()

    try:
        secret = _jwt_secret()

        payload = jwt.decode(
            token,
            secret,
            algorithms=[settings.jwt_algorithm],
            options={
                "require": [
                    "sub",
                    "role",
                    "iat",
                    "exp",
                ],
            },
        )

    except (jwt.PyJWTError, RuntimeError):
        return None

    user_id = payload.get("sub")
    role = payload.get("role")

    if not isinstance(user_id, str) or not user_id:
        return None

    if not isinstance(role, str) or role not in VALID_ROLES:
        return None

    version = payload.get("sv", 0)
    if type(version) is not int or version < 0:
        return None

    return Actor(actor_id=user_id, role=role, session_version=version)


def configured_keys() -> dict[str, str]:
    """Return valid development-only API keys."""

    settings = get_settings()

    if not settings.development_access_enabled:
        return {}

    keys = {
        ADMIN: settings.dev_reviewer_api_key.strip(),
        USER: settings.dev_user_api_key.strip(),
    }

    keys = {role: key for role, key in keys.items() if key}
    if any(len(key) < MIN_KEY_LENGTH for key in keys.values()):
        logger.error("Development API keys must meet the minimum length")
        return {}

    if len(set(keys.values())) != len(keys):
        logger.error(
            "Development API keys must be distinct"
        )
        return {}

    return keys


def _unauthorized(
    scheme: str = "Bearer",
) -> HTTPException:
    return HTTPException(
        status_code=401,
        detail="Missing or invalid credentials",
        headers={
            "WWW-Authenticate": scheme,
        },
    )


async def _validate_account(
    request: Request,
    actor: Actor,
) -> Actor:
    """Validate account status and current database permissions."""

    auth = getattr(request.app.state, "auth", None)

    if auth is None:
        logger.error(
            "Authentication service is unavailable"
        )
        raise HTTPException(
            status_code=503,
            detail="Authentication service unavailable",
        )

    # Local import avoids the AuthService/security import cycle.
    from app.services.auth_service import AuthError

    try:
        profile = await auth.get_profile(actor.actor_id)

    except AuthError as exc:
        if exc.status in (401, 403, 404):
            raise _unauthorized() from None

        raise HTTPException(
            status_code=503,
            detail="Authentication service unavailable",
        ) from None

    except Exception as exc:
        logger.error(
            "Account validation failed: %s",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=503,
            detail="Authentication service unavailable",
        ) from None

    if not profile.is_active:
        raise HTTPException(
            status_code=403,
            detail="This account is inactive",
        )

    if profile.role != actor.role or getattr(profile, "session_version", 0) != actor.session_version:
        raise HTTPException(
            status_code=401,
            detail="Account access changed. Please log in again.",
            headers={
                "WWW-Authenticate": "Bearer",
            },
        )

    return Actor(
        actor_id=profile.user_id,
        role=profile.role,
        session_version=actor.session_version,
    )


async def _authenticate(
    request: Request,
    creds: HTTPAuthorizationCredentials | None,
    *,
    allow_development_key: bool = False,
) -> Actor:
    """Authenticate a JWT; synthetic keys require explicit diagnostic scope."""

    if creds is not None:
        if creds.scheme.lower() != "bearer":
            raise _unauthorized()

        actor = decode_access_token(creds.credentials)

        if actor is None:
            logger.warning(
                "Rejected invalid Bearer token"
            )
            raise _unauthorized()

        return await _validate_account(
            request,
            actor,
        )

    # Do not fall back to API keys when an invalid
    # Authorization header was supplied.
    if request.headers.get("Authorization"):
        raise _unauthorized()

    key = request.headers.get("X-API-Key")

    if key and allow_development_key:
        for role, configured_key in configured_keys().items():
            if secrets.compare_digest(
                key.encode("utf-8"),
                configured_key.encode("utf-8"),
            ):
                # Preserve historical development actor IDs
                # so existing document/job ownership is retained.
                actor_id = (
                    "dev-reviewer"
                    if role == ADMIN
                    else "dev-user"
                )

                return Actor(
                    actor_id=actor_id,
                    role=role,
                )

    logger.warning(
        "Rejected request with missing or invalid credentials"
    )

    raise _unauthorized()


async def get_actor(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Security(bearer_scheme),
) -> Actor:
    """Business APIs always require a database-validated JWT."""
    return await _authenticate(request, creds)


async def require_development_admin(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Security(bearer_scheme),
) -> Actor:
    """Diagnostic-only authentication; never reuse on business routes."""
    if not get_settings().development_access_enabled:
        raise HTTPException(status_code=404, detail="Not found")
    actor = await _authenticate(request, creds, allow_development_key=True)
    if actor.role != ADMIN:
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    return actor


def require_role(*roles: Role):
    """Create a role-based authorization dependency."""

    allowed_roles = frozenset(roles)

    async def dependency(
        actor: Actor = Depends(get_actor),
    ) -> Actor:
        if actor.role not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail="Insufficient permissions",
            )

        return actor

    return dependency
