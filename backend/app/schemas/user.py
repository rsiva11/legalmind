
"""Public schemas for registration, login and user management."""

import re
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.core.roles import Role

UserRole = Role


class UserRegisterRequest(BaseModel):
    email: str = Field(
        min_length=5,
        max_length=254,
    )

    full_name: str = Field(
        min_length=1,
        max_length=120,
    )

    password: str = Field(
        min_length=8,
        max_length=128,
    )


    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Enter a valid email address")
        return value

    @field_validator("full_name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Full name is required")
        return value

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Password must not exceed 72 UTF-8 bytes")
        return value


class AdminUserCreateRequest(UserRegisterRequest):
    role: UserRole = "user"


class PasswordResetRequest(BaseModel):
    password: str = Field(min_length=8, max_length=72)

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Password must not exceed 72 UTF-8 bytes")
        return value


class UserLoginRequest(BaseModel):
    email: str = Field(
        min_length=5,
        max_length=254,
    )

    password: str = Field(
        min_length=1,
        max_length=128,
    )


class UserResponse(BaseModel):
    user_id: str
    email: str
    full_name: str
    role: UserRole
    is_active: bool
    created_at: datetime
    session_version: int = Field(default=0, exclude=True)

    @classmethod
    def from_record(
        cls,
        record,
    ) -> "UserResponse":
        return cls(
            user_id=record.user_id,
            email=record.email,
            full_name=record.full_name,
            role=record.role,
            is_active=record.is_active,
            created_at=record.created_at,
            session_version=record.session_version,
        )


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    user: UserResponse


class UserRoleUpdateRequest(BaseModel):
    role: UserRole
    is_active: bool | None = None
