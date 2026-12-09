
"""Explicit, idempotent migration to Admin/User roles."""

from __future__ import annotations

import argparse
import asyncio
import json

from app.config import get_settings
from app.core.roles import ADMIN, USER
from app.database.mongodb import (
    close_mongo_connection,
    connect_to_mongo,
    get_database,
)

LEGACY_ROLES = ("reviewer", "senior")
SUPPORTED_ROLES = (USER, ADMIN, *LEGACY_ROLES)


async def role_counts(collection) -> dict[str, int]:
    """Return aggregate account counts without personal data."""

    return {
        role: await collection.count_documents(
            {"role": role}
        )
        for role in SUPPORTED_ROLES
    }


async def migrate(*, apply: bool = False) -> dict:
    """Inspect or migrate legacy user roles."""

    try:
        await connect_to_mongo()

        settings = get_settings()

        collection = get_database()[
            settings.users_collection
        ]

        before = await role_counts(collection)

        unsupported = await collection.count_documents(
            {
                "role": {
                    "$nin": list(SUPPORTED_ROLES),
                },
            }
        )

        if unsupported:
            raise RuntimeError(
                f"Migration blocked: {unsupported} account(s) "
                "contain missing or unsupported roles."
            )

        eligible = (
            before["reviewer"]
            + before["senior"]
        )

        active_admin_candidates = (
            await collection.count_documents(
                {
                    "role": {
                        "$in": [
                            ADMIN,
                            *LEGACY_ROLES,
                        ],
                    },
                    "is_active": True,
                }
            )
        )

        report = {
            "database": settings.mongodb_db_name,
            "collection": settings.users_collection,
            "mode": "apply" if apply else "dry_run",
            "before": before,
            "eligible_accounts": eligible,
            "active_admin_candidates": (
                active_admin_candidates
            ),
            "modified_accounts": 0,
        }

        if not apply:
            report["status"] = "preview"
            return report

        if active_admin_candidates == 0:
            raise RuntimeError(
                "Migration blocked: no active administrator "
                "would remain after migration."
            )

        result = await collection.update_many(
            {
                "role": {
                    "$in": list(LEGACY_ROLES),
                },
            },
            {
                "$set": {
                    "role": ADMIN,
                },
            },
        )

        report["modified_accounts"] = (
            result.modified_count
        )

        after = await role_counts(collection)

        report["after"] = after

        remaining_legacy = (
            after["reviewer"]
            + after["senior"]
        )

        if remaining_legacy:
            raise RuntimeError(
                "Migration verification failed: "
                "legacy roles remain."
            )

        unsupported_after = (
            await collection.count_documents(
                {
                    "role": {
                        "$nin": [USER, ADMIN],
                    },
                }
            )
        )

        if unsupported_after:
            raise RuntimeError(
                "Migration verification failed: "
                "unsupported roles remain."
            )

        active_admins = (
            await collection.count_documents(
                {
                    "role": ADMIN,
                    "is_active": True,
                }
            )
        )

        if active_admins == 0:
            raise RuntimeError(
                "Migration verification failed: "
                "no active administrator exists."
            )

        report["active_admins"] = active_admins
        report["status"] = "completed"

        return report

    finally:
        await close_mongo_connection()


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Migrate LegalMind accounts to Admin/User roles."
        ),
    )

    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply migration. Default is read-only.",
    )

    args = parser.parse_args()

    try:
        report = asyncio.run(
            migrate(apply=args.apply)
        )

    except RuntimeError as exc:
        print(
            json.dumps(
                {
                    "status": "failed",
                    "message": str(exc),
                },
                indent=2,
            )
        )
        return 1

    except Exception as exc:
        print(
            json.dumps(
                {
                    "status": "failed",
                    "error_type": type(exc).__name__,
                },
                indent=2,
            )
        )
        return 1

    print(json.dumps(report, indent=2))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
