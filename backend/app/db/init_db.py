"""Schema bootstrap helpers for tests, demos and local resets.

Alembic owns the production schema; these helpers exist so a throwaway
database can be built (or torn down) in one call.
"""
from __future__ import annotations

import asyncio
import logging

from sqlalchemy.ext.asyncio import AsyncEngine

# Importing the package registers every mapper on Base.metadata.
import app.models  # noqa: F401
from app.db.base import Base
from app.db.session import engine as default_engine

logger = logging.getLogger(__name__)


async def create_all(engine: AsyncEngine | None = None) -> None:
    """Create every table (and native enum type) that does not yet exist."""
    target = engine or default_engine
    async with target.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("created %d tables", len(Base.metadata.tables))


async def drop_all(engine: AsyncEngine | None = None) -> None:
    """Drop every table and native enum type this metadata owns."""
    target = engine or default_engine
    async with target.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    logger.info("dropped %d tables", len(Base.metadata.tables))


async def reset_all(engine: AsyncEngine | None = None) -> None:
    """Drop then recreate - convenience for test fixtures."""
    await drop_all(engine)
    await create_all(engine)


if __name__ == "__main__":  # pragma: no cover - manual utility
    import sys

    command = sys.argv[1] if len(sys.argv) > 1 else "create"
    actions = {"create": create_all, "drop": drop_all, "reset": reset_all}
    if command not in actions:
        raise SystemExit(f"usage: python -m app.db.init_db [{'|'.join(actions)}]")
    logging.basicConfig(level=logging.INFO)
    asyncio.run(actions[command]())
