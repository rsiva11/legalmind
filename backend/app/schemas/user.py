
"""Public schemas for registration, login and user management."""

from datetime import datetime

from pydantic import BaseModel, Field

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
        )


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    user: UserResponse


class UserRoleUpdateRequest(BaseModel):
    role: UserRole
    is_active: bool | None = None
