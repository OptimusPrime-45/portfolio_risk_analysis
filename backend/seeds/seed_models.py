"""Seed the three model portfolios and their allocation bands.

The section 16 allocation table, one model per risk category::

    Conservative v1        equity 25 (20-35)  debt 60 (50-70)  cash 10 (5-15)  alternate 5 (0-10)
    Moderate Balanced v1   equity 55 (40-65)  debt 35 (25-45)  cash  7 (3-12)  alternate 3 (0-8)
    Aggressive Growth v1   equity 75 (65-85)  debt 18 (10-28)  cash  5 (2-8)   alternate 2 (0-7)

Every set sums to exactly 100, which the same validator the admin editor uses
re-checks on the way in - a seed that quietly wrote an invalid model would make
every ``ASSET_ALLOCATION_MISMATCH`` rebalancing figure wrong.

Demo Scenario 3 asserts that the insight "cites ``model_portfolio: Conservative
v1``", so the names below are load-bearing, not decorative.
"""
from __future__ import annotations

import asyncio
import sys

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.constants import AssetClass, RiskCategory
from app.engine.defaults import MODEL_ALLOCATIONS
from app.models.config import ModelPortfolio
from app.services.config_service import replace_allocations, validate_allocation_bands
from seeds import detail, seed_session, sid, step

__all__ = ["MODEL_NAMES", "seed_model_portfolios", "main"]

#: risk_category -> the exact name the demo script and insight citations use.
MODEL_NAMES: dict[str, str] = {
    RiskCategory.CONSERVATIVE.value: "Conservative v1",
    RiskCategory.MODERATE.value: "Moderate Balanced v1",
    RiskCategory.AGGRESSIVE.value: "Aggressive Growth v1",
}

DESCRIPTIONS: dict[str, str] = {
    RiskCategory.CONSERVATIVE.value: (
        "Capital preservation first: debt-led, with a small equity sleeve and a "
        "deliberate cash buffer."
    ),
    RiskCategory.MODERATE.value: (
        "Balanced growth and stability - the default mapping for a moderate risk "
        "profile."
    ),
    RiskCategory.AGGRESSIVE.value: (
        "Long-horizon growth: equity-led, with debt held for rebalancing rather "
        "than income."
    ),
}


async def seed_model_portfolios(db: AsyncSession, admin_id) -> dict[str, ModelPortfolio]:
    """Upsert one model portfolio per risk category. Returns ``risk_category -> model``."""
    step("Seeding model portfolios")
    out: dict[str, ModelPortfolio] = {}
    created = refreshed = 0

    for risk_category, name in MODEL_NAMES.items():
        bands = [
            {
                "asset_class": AssetClass(asset_class),
                "min_pct": band["min"],
                "target_pct": band["target"],
                "max_pct": band["max"],
            }
            for asset_class, band in MODEL_ALLOCATIONS[risk_category].items()
        ]
        # Same validator the admin editor calls: Sum(target) == 100 and
        # min <= target <= max per band.
        validated = validate_allocation_bands(bands)

        model_id = sid("model_portfolio", risk_category)

        def band_id(asset_class: str, _rc: str = risk_category):
            """Deterministic band key, so a reseed reproduces the same rows."""
            return sid("model_allocation", f"{_rc}:{asset_class}")

        model = (
            await db.execute(
                select(ModelPortfolio)
                .options(selectinload(ModelPortfolio.allocations))
                .where(ModelPortfolio.id == model_id)
            )
        ).scalars().first()

        if model is None:
            model = ModelPortfolio(
                id=model_id,
                name=name,
                risk_category=RiskCategory(risk_category),
                description=DESCRIPTIONS[risk_category],
                version=1,
                is_active=True,
                created_by=admin_id,
            )
            replace_allocations(model, validated, id_factory=band_id)
            db.add(model)
            created += 1
        else:
            model.name = name
            model.description = DESCRIPTIONS[risk_category]
            model.is_active = True
            current = {
                str(a.asset_class.value if hasattr(a.asset_class, "value") else a.asset_class): (
                    a.min_pct,
                    a.target_pct,
                    a.max_pct,
                )
                for a in model.allocations
            }
            wanted = {
                str(b["asset_class"]): (b["min_pct"], b["target_pct"], b["max_pct"])
                for b in validated
            }
            if current != wanted:
                replace_allocations(model, validated, id_factory=band_id)
                refreshed += 1

        out[risk_category] = model
        total = sum(b["target_pct"] for b in validated)
        detail(
            f"{name:<22} "
            + "  ".join(
                f"{b['asset_class']} {b['target_pct']:g}% ({b['min_pct']:g}-{b['max_pct']:g})"
                for b in validated
            )
            + f"  = {total:g}%"
        )

    await db.flush()
    detail(f"model_portfolios: {created} created, {refreshed} bands refreshed")
    return out


async def _main() -> None:
    from seeds.seed_demo_investors import seed_users

    async with seed_session() as db:
        users = await seed_users(db)
        await seed_model_portfolios(db, users["admin"].id)


def main() -> None:
    asyncio.run(_main())


if __name__ == "__main__":
    sys.exit(main())
