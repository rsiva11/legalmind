"""Provision an initial administrator from a trusted operator terminal."""
import asyncio
from getpass import getpass

from app.database.mongodb import connect_to_mongo, close_mongo_connection
from app.database.repositories.user_repository import MongoUserStore, _col
from app.schemas.user import AdminUserCreateRequest
from app.services.auth_service import AuthService


async def main() -> None:
    email = input("Administrator email: ")
    name = input("Full name: ")
    password = getpass("Password: ")
    if password != getpass("Confirm password: "):
        raise SystemExit("Passwords do not match.")
    request = AdminUserCreateRequest(email=email, full_name=name, password=password, role="admin")
    try:
        await connect_to_mongo()
        store = MongoUserStore()
        await store.ensure_indexes()
        if await _col().find_one({"role": "admin", "is_active": True}):
            raise SystemExit("An active administrator already exists. Use User management.")
        await AuthService(store).create_user(request)
        print("Administrator provisioned.")
    finally:
        await close_mongo_connection()


if __name__ == "__main__":
    asyncio.run(main())
