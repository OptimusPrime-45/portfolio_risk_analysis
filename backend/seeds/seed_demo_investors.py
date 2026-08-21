"""
Seed advisors, demo investors, their portfolios/snapshots/holdings, and goals.

Depends on seed_instruments and seed_models having run first - holdings resolve
instruments by scheme_code, and investors are attached to the model portfolio
matching their risk category.

Every number comes from seeds/demo_data.py, which the test suite verifies
independently: tests/unit/test_seed_data.py asserts these portfolios produce the
mandated demo findings to the rupee.
"""

import asyncio
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.db.session import AsyncSessionLocal
from app.models.config import ModelPortfolio
from app.models.goal import Goal
from app.models.instrument import Instrument
from app.models.investor import Investor
from app.models.portfolio import Holding, Portfolio, PortfolioSnapshot
from app.models.user import User
from seeds import demo_data as dd
from seeds._common import get_or_create_admin, get_user_by_email, log


async def _seed_advisors(db: AsyncSession) -> dict:
    advisors = {}
    created = 0

    for spec in dd.ADVISORS:
        user = await get_user_by_email(db, spec["email"])
        if user is None:
            user = User(
                email=spec["email"],
                password_hash=hash_password(spec["password"]),
                full_name=spec["full_name"],
                role="advisor",
                is_active=True,
            )
            db.add(user)
            await db.flush()
            created += 1
        advisors[spec["email"]] = user

    log(f"advisors: {created} created, {len(advisors) - created} already present")
    return advisors


async def _seed_investor_users(db: AsyncSession) -> None:
    created = 0
    existing = 0
    for spec in dd.DEMO_INVESTORS:
        email = f"{spec['client_code'].lower()}@example.com"
        user = await get_user_by_email(db, email)
        if user is None:
            user = User(
                email=email,
                password_hash=hash_password("password123"),
                full_name=spec["full_name"],
                role="investor",
                is_active=True,
            )
            db.add(user)
            await db.flush()
            created += 1
        else:
            existing += 1
    log(f"investor users: {created} created, {existing} already present")


async def _horizon_years(target: date) -> int:
    days = (target - date.today()).days
    return max(0, round(days / 365.25))


async def run(db: AsyncSession) -> None:
    await get_or_create_admin(db)
    advisors = await _seed_advisors(db)
    await _seed_investor_users(db)


    instruments = {
        i.scheme_code: i
        for i in (await db.execute(select(Instrument))).scalars().all()
        if i.scheme_code
    }
    if not instruments:
        raise RuntimeError(
            "No instruments found. Run seed_instruments before seed_demo_investors."
        )

    models = {
        m.risk_category: m
        for m in (await db.execute(select(ModelPortfolio))).scalars().all()
    }

    existing_codes = {
        i.client_code
        for i in (await db.execute(select(Investor))).scalars().all()
    }

    created = 0
    for spec in dd.DEMO_INVESTORS:
        if spec["client_code"] in existing_codes:
            continue

        advisor = advisors[spec["advisor_email"]]
        model = models.get(spec["risk_category"])
        goal_spec = spec["goal"]

        investor = Investor(
            advisor_id=advisor.id,
            client_code=spec["client_code"],
            full_name=spec["full_name"],
            email=f"{spec['client_code'].lower()}@example.com",
            age_band=spec["age_band"],
            risk_category=spec["risk_category"],
            investment_objective=spec["investment_objective"],
            segment=spec["segment"],
            model_portfolio_id=model.id if model else None,
            investment_horizon_years=await _horizon_years(goal_spec["target_date"]),
            kyc_status="verified",
            is_active=True,
        )
        db.add(investor)
        await db.flush()

        portfolio = Portfolio(
            investor_id=investor.id,
            name=f"{spec['full_name']} - Consolidated",
            base_currency="INR",
            source="seed",
            is_primary=True,
        )
        db.add(portfolio)
        await db.flush()

        rows = dd.holding_rows(spec)
        total_current = dd.portfolio_total(spec)
        total_invested = sum((r["invested_value"] for r in rows), Decimal("0"))

        snapshot = PortfolioSnapshot(
            portfolio_id=portfolio.id,
            as_of_date=dd.AS_OF_DATE,
            total_invested_value=total_invested,
            total_current_value=total_current,
            total_unrealised_gain=total_current - total_invested,
            cash_balance=dd.cash_balance(spec),
            holdings_count=len(rows),
            is_latest=True,
        )
        db.add(snapshot)
        await db.flush()

        for row in rows:
            instrument = instruments[row["instrument_code"]]
            db.add(
                Holding(
                    snapshot_id=snapshot.id,
                    instrument_id=instrument.id,
                    units=row["units"],
                    avg_cost_price=row["avg_cost_price"],
                    current_price=row["current_price"],
                    price_date=dd.AS_OF_DATE,
                    invested_value=row["invested_value"],
                    current_value=row["current_value"],
                    unrealised_gain=row["unrealised_gain"],
                    absolute_return_pct=row["absolute_return_pct"],
                    weight_pct=row["weight_pct"],
                )
            )

        db.add(
            Goal(
                investor_id=investor.id,
                goal_type=goal_spec["goal_type"],
                name=goal_spec["name"],
                target_amount=Decimal(goal_spec["target_amount"]),
                target_date=goal_spec["target_date"],
                annual_contribution=Decimal(goal_spec["annual_contribution"]),
                priority=goal_spec["priority"],
                notes=spec["scenario"],
                is_active=True,
                created_by=advisor.id,
            )
        )

        created += 1

    await db.flush()
    log(f"demo investors: {created} created, {len(existing_codes)} already present")


async def main() -> None:
    async with AsyncSessionLocal() as db:
        await run(db)
        await db.commit()


if __name__ == "__main__":
    asyncio.run(main())
