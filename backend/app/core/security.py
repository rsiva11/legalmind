import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.config import get_settings

logger = logging.getLogger(__name__)

MIN_KEY_LENGTH = 16
MIN_JWT_SECRET_LENGTH = 32
Role = Literal["user", "reviewer", "senior"]

bearer_scheme = HTTPBearer(
    auto_error=False, description="JWT Bearer token from /api/v1/auth/login"
)


class Actor(BaseModel):
    actor_id: str
    role: Role


def hash_password(password: str) -> str:
    """Hash a plain-text password with bcrypt."""
    raw = password.encode("utf-8")[:72]
    return bcrypt.hashpw(raw, bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Constant-time bcrypt password verification."""
    try:
        raw = password.encode("utf-8")[:72]
        return bcrypt.checkpw(raw, password_hash.encode("utf-8"))
    except ValueError:
        return False


def _jwt_secret() -> str:
    secret = get_settings().jwt_secret_key.strip()
    if len(secret) < MIN_JWT_SECRET_LENGTH:
        raise RuntimeError(
            f"JWT_SECRET_KEY must be at least {MIN_JWT_SECRET_LENGTH} characters in backend/.env"
        )
    return secret


def create_access_token(
    user_id: str,
    role: Role,
    *,
    expires_minutes: int | None = None,
) -> str:
    """Create a signed JWT access token."""
    settings = get_settings()
    minutes = expires_minutes if expires_minutes is not None else settings.jwt_expire_minutes
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
    }
    return jwt.encode(payload, _jwt_secret(), algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> Actor | None:
    """Verify and decode a JWT access token, returning Actor or None if invalid."""
    settings = get_settings()
    secret = settings.jwt_secret_key.strip()
    if len(secret) < MIN_JWT_SECRET_LENGTH:
        return None
    try:
        payload = jwt.decode(token, secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        return None

    sub = payload.get("sub")
    role = payload.get("role")
    if not isinstance(sub, str) or not sub or role not in ("user", "reviewer", "senior"):
        return None
    return Actor(actor_id=sub, role=role)


def configured_keys() -> dict[str, str]:
    """Role -> key, for keys that are set, long enough and distinct. Anything else counts as not set."""
    s = get_settings()
    keys = {"reviewer": s.dev_reviewer_api_key.strip(), "user": s.dev_user_api_key.strip()}
    keys = {role: k for role, k in keys.items() if len(k) >= MIN_KEY_LENGTH}
    if len(set(keys.values())) < len(keys):  # one key for both roles would let a user act as a reviewer
        return {}
    return keys


def _unauthorized(scheme: str = "ApiKey") -> HTTPException:
    return HTTPException(
        status_code=401,
        detail="Missing or invalid credentials",
        headers={"WWW-Authenticate": scheme},
    )

async def get_actor(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Security(bearer_scheme),
) -> Actor:
    if creds is not None:
        if creds.scheme.lower() == "bearer":
            actor = decode_access_token(creds.credentials)
            if actor is not None:
                return actor
        logger.warning("Rejected an API request: invalid Bearer token")
        raise _unauthorized("Bearer")

    key = request.headers.get("X-API-Key")
    if key:
        for role, secret in configured_keys().items():
            if secrets.compare_digest(key.encode(), secret.encode()):
                return Actor(actor_id=f"dev-{role}", role=role)

    logger.warning("Rejected an API request: missing or invalid credentials")
    raise _unauthorized("ApiKey")

def require_role(*roles: Role):
    async def dependency(actor: Actor = Depends(get_actor)) -> Actor:
        if actor.role not in roles:
            raise HTTPException(status_code=403, detail="This action needs a different role")
        return actor

    return dependency