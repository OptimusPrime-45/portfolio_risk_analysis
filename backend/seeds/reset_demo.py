"""
One-command demo reset.

    python -m seeds.reset_demo --force

DESTRUCTIVE. Drops every table in the public schema, re-runs all migrations, and
re-seeds. `--force` is required precisely because this is the kind of command
someone runs from the wrong terminal at 2am.

WHY IT DROPS RATHER THAN DOWNGRADES: `alembic downgrade base` only unwinds what
the migrations created. A schema that has drifted - a table made by hand, a
half-applied migration - would survive and then collide on the way back up.
Dropping the schema outright is the only reset that is genuinely idempotent.

The Phase 8 exit criterion is that the demo runs end to end TWICE from clean
with no manual intervention (Readme S13). This is the command that makes the
second run identical to the first.
"""

import argparse
import asyncio
import sys

from sqlalchemy import text

from app.core.config import settings
from app.db.session import AsyncSessionLocal, engine


async def drop_public_schema() -> None:
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
    print("  dropped and recreated schema public")


def run_migrations() -> None:
    """
    Apply every migration.

    MUST NOT be called from inside a running event loop. alembic/env.py calls
    asyncio.run() itself, and nesting that raises
    "asyncio.run() cannot be called from a running event loop" - which, in a
    reset, happens AFTER the schema has been dropped and leaves the database
    empty. That is why main() runs the three phases separately rather than
    wrapping the whole reset in one asyncio.run().
    """
    from alembic import command
    from alembic.config import Config

    command.upgrade(Config("alembic.ini"), "head")
    print("  migrations applied to head")


async def seed_everything() -> None:
    from seeds import (
        seed_demo_investors,
        seed_instruments,
        seed_models,
        seed_rules,
    )

    async with AsyncSessionLocal() as db:
        for label, step in [
            ("instruments", seed_instruments.run),
            ("rules & scoring", seed_rules.run),
            ("model portfolios & assumptions", seed_models.run),
            ("demo investors, portfolios & goals", seed_demo_investors.run),
        ]:
            print(f"  seeding {label}")
            await step(db)
        await db.commit()


async def _drop_step() -> None:
    await drop_public_schema()
    await engine.dispose()


async def _seed_step() -> None:
    await seed_everything()
    await engine.dispose()


def main() -> int:
    """
    Three phases, each with its own event-loop lifetime:

        drop (async)  ->  migrate (sync, NO loop)  ->  seed (async)

    See run_migrations() for why the middle step cannot live inside a loop.
    """
    parser = argparse.ArgumentParser(description="Reset the demo database from clean.")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Required. Confirms you intend to drop every table.",
    )
    args = parser.parse_args()

    target = settings.database_url.split("@")[-1]

    if not args.force:
        print(
            "\nThis DROPS every table in the public schema of:\n"
            f"    {target}\n\n"
            "Re-run with --force if that is what you want.\n"
        )
        return 1

    print(f"\nResetting demo database at {target}\n")

    try:
        asyncio.run(_drop_step())
    except Exception as exc:  # noqa: BLE001
        print(f"\n  FAILED to drop schema: {type(exc).__name__}: {exc}")
        print("  Check DATABASE_URL and that the user owns the schema.\n")
        return 1

    try:
        run_migrations()
    except Exception as exc:  # noqa: BLE001
        print(f"\n  FAILED to migrate: {type(exc).__name__}: {exc}")
        print("  The schema is dropped but empty. Fix, then re-run this command.\n")
        return 1

    try:
        asyncio.run(_seed_step())
    except Exception as exc:  # noqa: BLE001
        print(f"\n  FAILED to seed: {type(exc).__name__}: {exc}")
        print("  Schema and migrations are in place; re-run to retry seeding.\n")
        return 1

    print(
        "\nReset complete. Next:\n"
        "  python -m scripts.preflight        verify everything lines up\n"
        "  uvicorn app.main:app --reload      start the API\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
