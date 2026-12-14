
"""Internal user record stored in MongoDB."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.core.roles import Role, USER

UserRole = Role


class UserRecord(BaseModel):
    user_id: str
    email: str
    full_name: str = Field(
        min_length=1,
        max_length=120,
    )
    role: UserRole = USER
    password_hash: str
    is_active: bool = True
    created_at: datetime
    session_version: int = Field(default=0, ge=0)
