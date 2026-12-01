"""MongoDB repository for LegalMind users."""

from pymongo.errors import DuplicateKeyError

from app.config import get_settings
from app.database.mongodb import get_database


def _col():
    return get_database()[get_settings().users_collection]


def _rename(doc: dict) -> dict:
    doc["user_id"] = doc.pop("_id")
    return doc


class UserAlreadyExistsError(Exception):
    """Raised when registering an email that is already in use."""


class MongoUserStore:
    """Stores user records as plain dicts. The user_id is the primary key."""

    async def ensure_indexes(self) -> None:
        await _col().create_index("email", unique=True)

    async def create(self, doc: dict) -> None:
        body = {k: v for k, v in doc.items() if k != "user_id"}
        body["_id"] = doc["user_id"]
        try:
            await _col().insert_one(body)
        except DuplicateKeyError:
            raise UserAlreadyExistsError("Email is already registered") from None

    async def get_by_id(self, user_id: str) -> dict | None:
        doc = await _col().find_one({"_id": user_id})
        return _rename(doc) if doc else None

    async def get_by_email(self, email: str) -> dict | None:
        doc = await _col().find_one({"email": email.strip().lower()})
        return _rename(doc) if doc else None