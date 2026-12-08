"""Credential-safe checks for the Windows launcher."""

import argparse
import json
import os
from datetime import datetime, timedelta, timezone

from alembic import command
from alembic.config import Config
from sqlalchemy import select

from backend.refyn.api import worker_presence
from backend.refyn.auth import OwnerAuthentication
from backend.refyn.database import configured_engine


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("check", choices=["migrate", "database", "worker", "scanners"])
    check = parser.parse_args().check
    if check == "scanners":
        from backend.refyn.scanner_inventory import scanner_inventory

        for name, scanner in scanner_inventory()["tools"].items():
            print(
                f"{name}: {scanner['status']}"
                + (f" ({scanner['version']})" if scanner["version"] else "")
            )
        return 0
    try:
        if check == "migrate":
            OwnerAuthentication(None, json.loads(os.environ["REFYN_TOKEN_OWNERS"]))
            command.upgrade(Config("alembic.ini"), "head")
        with configured_engine().connect() as db:
            if check == "worker":
                recent = datetime.now(timezone.utc) - timedelta(seconds=20)
                return int(
                    db.execute(
                        select(worker_presence.c.id)
                        .where(worker_presence.c.seen_at > recent)
                        .limit(1)
                    ).first()
                    is None
                )
            db.execute(select(1))
            print(f"{db.dialect.name} database reachable.")
    except (KeyError, ValueError, TypeError):
        print("Invalid local configuration. Check DATABASE_URL and REFYN_TOKEN_OWNERS.")
        return 1
    except Exception as error:
        original = getattr(error, "orig", error)
        message = str(original).lower()
        hints = (
            (
                "password authentication failed",
                "The database rejected the password. Check the configured credentials.",
            ),
            (
                "tenant or user not found",
                "The pooler rejected the user. Check the Supabase session-pooler username.",
            ),
            ("translate host", "Database hostname could not be resolved."),
            ("timeout", "Database connection timed out."),
            (
                "no such table",
                "Database schema is missing. Run setup.bat or start.bat.",
            ),
        )
        print(
            next(
                (hint for key, hint in hints if key in message),
                f"{check.capitalize()} check failed ({type(original).__name__}). Check DATABASE_URL and database permissions.",
            )
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
