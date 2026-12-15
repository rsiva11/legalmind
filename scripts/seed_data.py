"""Explicit, interactive first-admin provisioning for synthetic test databases.

No sample users, passwords, contracts or legal rules are inserted automatically.
"""
import argparse
import asyncio
import os
from pathlib import Path
import sys

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--create-admin", action="store_true",
                        help="Interactively provision the first test administrator")
    args = parser.parse_args()
    if not args.create_admin:
        parser.print_help()
        return 0
    os.chdir(BACKEND)
    from app.config import get_settings
    from app.bootstrap_admin import main as bootstrap_admin
    if get_settings().app_env not in {"development", "testing", "test"}:
        parser.error("Test seeding is disabled outside development/testing")
    if input("Confirm this is a dedicated synthetic database (type TEST): ") != "TEST":
        print("Cancelled; no data changed.")
        return 1
    asyncio.run(bootstrap_admin())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
