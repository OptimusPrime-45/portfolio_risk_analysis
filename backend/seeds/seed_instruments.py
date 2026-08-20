"""Seed the instrument master from the demo catalogue."""

import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import AsyncSessionLocal
from app.models.instrument import Instrument
from seeds import demo_data as dd
from seeds._common import log


async def run(db: AsyncSession) -> None:
    result = await db.execute(select(Instrument))
    existing = {i.scheme_code: i for i in result.scalars().all() if i.scheme_code}

    created = 0
    for spec in dd.INSTRUMENTS:
        if spec["code"] in existing:
            continue
        db.add(
            Instrument(
                scheme_code=spec["code"],
                name=spec["name"],
                instrument_type=spec["instrument_type"],
                asset_class=spec["asset_class"],
                sub_category=spec.get("sub_category"),
                sector=spec.get("sector"),
                amc_or_issuer=spec.get("amc_or_issuer"),
                currency=spec.get("currency", "INR"),
                is_unmapped=False,
                is_active=True,
            )
        )
        created += 1

    await db.flush()
    log(f"instruments: {created} created, {len(existing)} already present")


async def main() -> None:
    async with AsyncSessionLocal() as db:
        await run(db)
        await db.commit()


if __name__ == "__main__":
    asyncio.run(main())
