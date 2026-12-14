
"""MongoDB repository for LegalMind users."""

from pymongo.errors import DuplicateKeyError

from app.config import get_settings
from app.core.roles import (
    ADMIN,
    LEGACY_ADMIN_ROLES,
    Role,
    is_valid_role,
)
from app.database.mongodb import get_database


def _col():
    return get_database()[get_settings().users_collection]


def _rename(doc: dict) -> dict:
    doc["user_id"] = doc.pop("_id")
    return doc


class UserAlreadyExistsError(Exception):
    """Raised when registering an existing email."""


class MongoUserStore:
    """Persistent user storage and role management."""

    async def ensure_indexes(self) -> None:
        await _col().create_index("email", unique=True)

    async def migrate_legacy_roles(self) -> int:
        """Convert existing reviewer and senior roles to admin.

        The operation is idempotent and preserves user IDs,
        account status, credentials and document ownership.
        """
        result = await _col().update_many(
            {
                "role": {
                    "$in": sorted(LEGACY_ADMIN_ROLES),
                },
            },
            {
                "$set": {
                    "role": ADMIN,
                },
            },
        )
        return result.modified_count

    async def create(self, doc: dict) -> None:
        if not is_valid_role(doc.get("role", "")):
            raise ValueError("Invalid user role")

        body = {
            k: v
            for k, v in doc.items()
            if k != "user_id"
        }
        body["_id"] = doc["user_id"]

        try:
            await _col().insert_one(body)
        except DuplicateKeyError:
            raise UserAlreadyExistsError(
                "Email is already registered"
            ) from None

    async def get_by_id(
        self,
        user_id: str,
    ) -> dict | None:
        doc = await _col().find_one({"_id": user_id})
        return _rename(doc) if doc else None

    async def get_by_email(
        self,
        email: str,
    ) -> dict | None:
        doc = await _col().find_one({
            "email": email.strip().lower(),
        })
        return _rename(doc) if doc else None

    async def list_users(
        self,
        limit: int = 50,
    ) -> list[dict]:
        cursor = (
            _col()
            .find({})
            .sort("created_at", -1)
            .limit(limit)
        )

        return [
            _rename(doc)
            async for doc in cursor
        ]

    async def update_role(
        self,
        user_id: str,
        role: Role,
        is_active: bool | None = None,
    ) -> dict | None:
        if not is_valid_role(role):
            raise ValueError("Invalid user role")

        fields: dict = {"role": role}

        if is_active is not None:
            fields["is_active"] = is_active

        result = await _col().update_one(
            {"_id": user_id},
            {"$set": fields, "$inc": {"session_version": 1}},
        )

        if result.matched_count == 0:
            return None

        return await self.get_by_id(user_id)

    async def reset_password(self, user_id: str, password_hash: str) -> bool:
        result = await _col().update_one(
            {"_id": user_id},
            {"$set": {"password_hash": password_hash}, "$inc": {"session_version": 1}},
        )
        return result.matched_count == 1

    async def delete_user(self, user_id: str) -> bool:
        result = await _col().delete_one({"_id": user_id})
        return result.deleted_count == 1
