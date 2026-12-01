"""Internal user record stored in MongoDB."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

UserRole = Literal["user", "reviewer", "senior"]


class UserRecord(BaseModel):
    user_id: str
    email: str
    full_name: str = Field(min_length=1, max_length=120)
    role: UserRole = "user"
    password_hash: str
    is_active: bool = True
    created_at: datetime