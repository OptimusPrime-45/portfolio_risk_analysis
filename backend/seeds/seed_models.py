"""
Seed model portfolios (with their allocation bands) and the baseline
capital-market assumption set.

The assumption set is the governed input the scenario engine reasons from. It is
seeded as version 1 and left ACTIVE; the demo's closing scene creates version 2
through the admin API rather than here, so the before/after comparison has real
history to show.
"""

import asyncio
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import AsyncSessionLocal
from app.models.assumption import AssumptionEntry, AssumptionSet
from app.models.config import ModelAllocation, ModelPortfolio
from seeds import demo_data as dd
from seeds._common import get_or_create_admin, log


async def _seed_model_portfolios(db: AsyncSession, actor_id) -> None:
    result = await db.execute(select(ModelPortfolio))
    existing = {m.risk_category for m in result.scalars().all()}

    created = 0
    for spec in dd.MODEL_PORTFOLIOS:
        if spec["risk_category"] in existing:
            continue

        portfolio = ModelPortfolio(
            name=spec["name"],
            risk_category=spec["risk_category"],
            description=spec["description"],
            version=spec["version"],
            is_active=True,
            created_by=actor_id,
        )
        db.add(portfolio)
        await db.flush()

        for asset_class, band in dd.MODEL_ALLOCATIONS[spec["risk_category"]].items():
            db.add(
                ModelAllocation(
                    model_portfolio_id=portfolio.id,
                    asset_class=asset_class,
                    min_pct=band["min_pct"],
                    target_pct=band["target_pct"],
                    max_pct=band["max_pct"],
                )
            )
        created += 1

    await db.flush()
    log(f"model portfolios: {created} created")


async def _seed_assumption_set(db: AsyncSession, actor_id) -> None:
    result = await db.execute(
        select(AssumptionSet).where(AssumptionSet.is_active.is_(True))
    )
    if result.scalars().first():
        log("assumption set: an active set already exists")
        return

    spec = dd.ASSUMPTION_SET
    assumption_set = AssumptionSet(
        name=spec["name"],
        description=spec["description"],
        version=1,
        concentration_k=spec["concentration_k"],
        # Stored as strings: Decimal is not JSON-serialisable, and floats would
        # introduce drift into a number the product promises is reproducible.
        correlations_json={k: str(v) for k, v in spec["correlations"].items()},
        is_active=True,
        effective_from=datetime.now(timezone.utc),
        created_by=actor_id,
    )
    db.add(assumption_set)
    await db.flush()

    for entry in spec["entries"]:
        db.add(
            AssumptionEntry(
                assumption_set_id=assumption_set.id,
                asset_class=entry["asset_class"],
                expected_return_pct=entry["expected_return_pct"],
                volatility_pct=entry["volatility_pct"],
            )
        )

    await db.flush()
    log(f"assumption set: created v1 with {len(spec['entries'])} asset classes")


async def run(db: AsyncSession) -> None:
    admin = await get_or_create_admin(db)
    await _seed_model_portfolios(db, admin.id)
    await _seed_assumption_set(db, admin.id)


async def main() -> None:
    async with AsyncSessionLocal() as db:
        await run(db)
        await db.commit()


if __name__ == "__main__":
    asyncio.run(main())
