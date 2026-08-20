"""
One command to seed everything, in dependency order.

    python -m seeds.seed_all

Idempotent: every step skips what already exists, so running it twice leaves the
database in the same state. That is the Phase 8 exit criterion - the demo must
run end to end twice from clean without manual intervention (Readme S13).

Order matters:
  instruments -> holdings resolve against them
  rules       -> analysis needs definitions, configs, bands and scoring settings
  models      -> investors attach to a model portfolio; assumptions must exist
                 before any goal projection can run
  investors   -> depends on all three
"""

import asyncio

from app.db.session import AsyncSessionLocal
from seeds import (
    seed_demo_investors,
    seed_instruments,
    seed_models,
    seed_rules,
)


STEPS = [
    ("instruments", seed_instruments.run),
    ("rules & scoring", seed_rules.run),
    ("model portfolios & assumptions", seed_models.run),
    ("demo investors, portfolios & goals", seed_demo_investors.run),
]


async def main() -> None:
    async with AsyncSessionLocal() as db:
        for label, step in STEPS:
            print(f"[seed] {label}")
            await step(db)
        await db.commit()

    print("\n[seed] complete. Demo scenarios ready:")
    from seeds import demo_data as dd
    for investor in dd.DEMO_INVESTORS:
        print(f"  {investor['client_code']:14} {investor['scenario']}")


if __name__ == "__main__":
    asyncio.run(main())
