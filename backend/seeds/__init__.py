"""Deterministic, idempotent seed scripts.

Every seeded row gets a **UUID5** derived from a stable natural key rather than a
random UUID4. That single choice is what makes the demo reproducible: after
``python -m seeds.run_all --reset`` the primary keys are byte-identical to the
previous run, so a bookmarked insight URL, a screenshot and a cached API response
all still line up. It also makes the seeds trivially idempotent - "does this row
exist?" is a primary-key lookup, not a fuzzy match on name.

Run order matters and is enforced by :mod:`seeds.run_all`::

    users -> model portfolios -> rules & configs -> instruments -> investors

Numbers are never re-typed here. Thresholds come from
:mod:`app.engine.defaults` (the README section 16 tables as importable data) and
holdings come from ``data/synthetic/*.csv``, so the seeded database and the
engine's unit tests cannot drift apart.
"""
from __future__ import annotations

import sys
import uuid
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path
from typing import Any, AsyncIterator

# Ensure UTF-8 output on Windows consoles
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import REPO_ROOT
from app.db.session import AsyncSessionLocal

__all__ = [
    "SEED_NAMESPACE",
    "sid",
    "seed_session",
    "SYNTHETIC_DIR",
    "banner",
    "step",
    "detail",
    "rupees",
    "dec",
]

#: Root namespace for every seeded primary key. Changing this string re-keys the
#: entire demo dataset, so it is deliberately never derived from anything
#: environmental (no hostname, no timestamp).
SEED_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_DNS, "ps03.portfolio-intelligence.seed")

SYNTHETIC_DIR: Path = REPO_ROOT / "data" / "synthetic"


def sid(kind: str, key: str) -> uuid.UUID:
    """Stable primary key for a seeded row: ``sid("investor", "MODERATE-01")``."""
    return uuid.uuid5(SEED_NAMESPACE, f"{kind}:{key}")


@asynccontextmanager
async def seed_session() -> AsyncIterator[AsyncSession]:
    """One session for a whole seed step, committed at the end."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


def dec(value: Any, default: str = "0") -> Decimal:
    if value is None or value == "":
        return Decimal(default)
    return Decimal(str(value).strip())


def rupees(value: Any) -> str:
    from app.utils.money import format_rupees

    return format_rupees(value)


# ---------------------------------------------------------------------------
# Console output - the seed run is part of the demo, so it has to read well
# ---------------------------------------------------------------------------
def banner(text: str) -> None:
    line = "=" * max(len(text) + 4, 60)
    print(f"\n{line}\n  {text}\n{line}")


def step(text: str) -> None:
    print(f"\n-- {text}")


def detail(text: str) -> None:
    print(f"   {text}")
