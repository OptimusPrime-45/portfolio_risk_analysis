"""Seed the demo cast: one admin, two advisors, five investors and their portfolios.

Each investor is wired to the matching file in ``data/synthetic/``, so the seeded
snapshot totals are exactly the ones ``data/synthetic/README.md`` asserts::

    MODERATE-01      Rs 20,00,000  10 holdings   sector concentration     (Demo 1)
    MODERATE-02      Rs 21,00,000  10 holdings   idle cash                (Demo 2)
    CONSERVATIVE-01  Rs 20,00,000   8 holdings   allocation mismatch      (Demo 3)
    MODERATE-04      Rs 20,00,000  10 holdings   single-stock dominance   (Demo 4)
    AGGRESSIVE-01    Rs 50,00,000  12 holdings   AMC + fund overlap       (bonus)

The two advisors differ in exactly one field: ``can_override_thresholds``. Priya
has it, Rahul does not, which makes the delegation guard in README section 17
demonstrable live - the same investor-scope threshold write succeeds for one and
is refused for the other.

Prices are taken from the CSV verbatim; nothing here derives a number the file
does not already contain, so a reset restores the demo exactly.
"""
from __future__ import annotations

import asyncio
import sys
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.constants import (
    AgeBand,
    InvestmentObjective,
    KycStatus,
    PortfolioSource,
    RiskCategory,
    Role,
    Segment,
)
from app.core.security import hash_password
from app.models.config import ModelPortfolio
from app.models.instrument import Instrument
from app.models.investor import Investor
from app.models.portfolio import Holding, Portfolio, PortfolioSnapshot
from app.models.user import AdvisorProfile, User
from seeds import SYNTHETIC_DIR, banner, dec, detail, rupees, seed_session, sid, step
from seeds.seed_instruments import instrument_key, read_holdings_csv

__all__ = [
    "DEMO_PASSWORDS",
    "USER_SPECS",
    "DEMO_INVESTORS",
    "seed_users",
    "seed_demo_investors",
    "print_credentials",
    "main",
]

ZERO = Decimal("0")

#: Demo credentials. Printed at the end of every seed run so the demo never
#: depends on someone remembering them.
DEMO_PASSWORDS: dict[str, str] = {
    "admin@ps03.demo": "Admin@12345",
    "priya.sharma@ps03.demo": "Advisor@12345",
    "rahul.verma@ps03.demo": "Advisor@12345",
}

USER_SPECS: list[dict[str, Any]] = [
    {
        "key": "admin",
        "email": "admin@ps03.demo",
        "full_name": "Ananya Iyer",
        "role": Role.ADMIN,
        "phone": "+91 98200 10001",
        "profile": None,
    },
    {
        "key": "advisor_delegated",
        "email": "priya.sharma@ps03.demo",
        "full_name": "Priya Sharma",
        "role": Role.ADVISOR,
        "phone": "+91 98200 20002",
        "profile": {
            "employee_code": "ADV-001",
            "branch": "Mumbai - Nariman Point",
            "segment_focus": Segment.AFFLUENT,
            # Delegated: may write investor-scope thresholds.
            "can_override_thresholds": True,
        },
    },
    {
        "key": "advisor_standard",
        "email": "rahul.verma@ps03.demo",
        "full_name": "Rahul Verma",
        "role": Role.ADVISOR,
        "phone": "+91 98200 30003",
        "profile": {
            "employee_code": "ADV-002",
            "branch": "Bengaluru - Indiranagar",
            "segment_focus": Segment.HNI,
            # Not delegated: the same write is refused with a 403.
            "can_override_thresholds": False,
        },
    },
]

DEMO_INVESTORS: list[dict[str, Any]] = [
    {
        "client_code": "MODERATE-01",
        "full_name": "Rohit Deshpande",
        "email": "rohit.deshpande@example.com",
        "phone": "+91 99300 11111",
        "advisor": "advisor_delegated",
        "risk_category": RiskCategory.MODERATE,
        "segment": Segment.AFFLUENT,
        "age_band": AgeBand.B30_45,
        "investment_objective": InvestmentObjective.GROWTH,
        "investment_horizon_years": 10,
        "csv": "moderate-01-sector-concentration.csv",
        "portfolio_name": "Consolidated CAS",
        "scenario": "Demo 1 - sector concentration 42% vs 30%",
        "expected_value": Decimal("2000000.00"),
        "expected_holdings": 10,
    },
    {
        "client_code": "MODERATE-02",
        "full_name": "Sneha Kulkarni",
        "email": "sneha.kulkarni@example.com",
        "phone": "+91 99300 22222",
        "advisor": "advisor_delegated",
        "risk_category": RiskCategory.MODERATE,
        "segment": Segment.AFFLUENT,
        "age_band": AgeBand.B30_45,
        "investment_objective": InvestmentObjective.GROWTH,
        "investment_horizon_years": 12,
        "csv": "moderate-02-idle-cash.csv",
        "portfolio_name": "Consolidated CAS",
        "scenario": "Demo 2 - idle cash Rs 4.2L vs Rs 2L",
        "expected_value": Decimal("2100000.00"),
        "expected_holdings": 10,
    },
    {
        "client_code": "CONSERVATIVE-01",
        "full_name": "Meera Raghavan",
        "email": "meera.raghavan@example.com",
        "phone": "+91 99300 33333",
        "advisor": "advisor_delegated",
        "risk_category": RiskCategory.CONSERVATIVE,
        "segment": Segment.MASS,
        "age_band": AgeBand.OVER_60,
        "investment_objective": InvestmentObjective.PRESERVATION,
        "investment_horizon_years": 5,
        "csv": "conservative-01-allocation-mismatch.csv",
        "portfolio_name": "Retirement corpus",
        "scenario": "Demo 3 - 68% equity against a 20-35 conservative band",
        "expected_value": Decimal("2000000.00"),
        "expected_holdings": 8,
    },
    {
        "client_code": "MODERATE-04",
        "full_name": "Arjun Nair",
        "email": "arjun.nair@example.com",
        "phone": "+91 99300 44444",
        "advisor": "advisor_standard",
        "risk_category": RiskCategory.MODERATE,
        "segment": Segment.AFFLUENT,
        "age_band": AgeBand.B45_60,
        "investment_objective": InvestmentObjective.GROWTH,
        "investment_horizon_years": 8,
        "csv": "moderate-04-single-stock-dominance.csv",
        "portfolio_name": "Consolidated CAS",
        "scenario": "Demo 4 - one stock at 31% against a 15% limit",
        "expected_value": Decimal("2000000.00"),
        "expected_holdings": 10,
    },
    {
        "client_code": "AGGRESSIVE-01",
        "full_name": "Vikram Shetty",
        "email": "vikram.shetty@example.com",
        "phone": "+91 99300 55555",
        "advisor": "advisor_standard",
        "risk_category": RiskCategory.AGGRESSIVE,
        "segment": Segment.HNI,
        "age_band": AgeBand.B30_45,
        "investment_objective": InvestmentObjective.GROWTH,
        "investment_horizon_years": 15,
        "csv": "aggressive-01-amc-and-overlap.csv",
        "portfolio_name": "Growth book",
        "scenario": "Bonus - HDFC AMC at 42% plus a fund-overlap pair",
        "expected_value": Decimal("5000000.00"),
        "expected_holdings": 12,
    },
]


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
async def seed_users(db: AsyncSession) -> dict[str, User]:
    """Upsert the admin and the two advisors. Returns ``spec key -> User``."""
    step("Seeding users")
    out: dict[str, User] = {}
    created = 0

    for spec in USER_SPECS:
        user_id = sid("user", spec["email"])
        user = (
            await db.execute(
                select(User).options(selectinload(User.advisor_profile)).where(User.id == user_id)
            )
        ).scalars().first()
        if user is None:
            user = (
                await db.execute(
                    select(User)
                    .options(selectinload(User.advisor_profile))
                    .where(User.email == spec["email"])
                )
            ).scalars().first()

        if user is None:
            user = User(
                id=user_id,
                email=spec["email"],
                password_hash=hash_password(DEMO_PASSWORDS[spec["email"]]),
                full_name=spec["full_name"],
                role=spec["role"],
                phone=spec["phone"],
                is_active=True,
            )
            db.add(user)
            await db.flush()
            created += 1
        else:
            user.full_name = spec["full_name"]
            user.role = spec["role"]
            user.phone = spec["phone"]
            user.is_active = True

        profile_spec = spec["profile"]
        if profile_spec:
            # Queried explicitly rather than through ``user.advisor_profile``: on a
            # row this function just inserted the relationship is unloaded, and a
            # lazy load inside an async session raises MissingGreenlet.
            profile = (
                await db.execute(
                    select(AdvisorProfile).where(AdvisorProfile.user_id == user.id)
                )
            ).scalars().first()
            if profile is None:
                profile = AdvisorProfile(
                    id=sid("advisor_profile", spec["email"]), user_id=user.id, employee_code=""
                )
                db.add(profile)
            profile.employee_code = profile_spec["employee_code"]
            profile.branch = profile_spec["branch"]
            profile.segment_focus = profile_spec["segment_focus"]
            profile.can_override_thresholds = profile_spec["can_override_thresholds"]

        out[spec["key"]] = user

    await db.flush()
    for spec in USER_SPECS:
        user = out[spec["key"]]
        flag = ""
        if spec["profile"]:
            flag = (
                "  can_override_thresholds=TRUE"
                if spec["profile"]["can_override_thresholds"]
                else "  can_override_thresholds=false"
            )
        detail(f"{user.email:<28} {str(user.role):<8} {user.full_name}{flag}")
    detail(f"users: {created} created, {len(out) - created} refreshed")
    return out


# ---------------------------------------------------------------------------
# Portfolios
# ---------------------------------------------------------------------------
def _holding_values(row: dict[str, Any]) -> dict[str, Any]:
    """``current_value = units x current_price``, ``invested = units x avg_cost``."""
    units = dec(row["units"])
    current_price = dec(row["current_price"])
    avg_cost = dec(row["avg_cost_price"]) if row.get("avg_cost_price") else None

    current_value = (units * current_price).quantize(Decimal("0.01"))
    invested_value = (
        (units * avg_cost).quantize(Decimal("0.01")) if avg_cost is not None else ZERO
    )
    unrealised = (current_value - invested_value) if invested_value > ZERO else ZERO
    absolute_return = (
        (unrealised / invested_value * Decimal(100)).quantize(Decimal("0.0001"))
        if invested_value > ZERO
        else None
    )
    return {
        "units": units,
        "avg_cost_price": avg_cost,
        "current_price": current_price,
        "current_value": current_value,
        "invested_value": invested_value,
        "unrealised_gain": unrealised,
        "absolute_return_pct": absolute_return,
    }


def _parse_date(value: str | None) -> date | None:
    from datetime import datetime

    return datetime.strptime(value, "%Y-%m-%d").date() if value else None


async def _seed_portfolio(
    db: AsyncSession,
    spec: dict[str, Any],
    investor: Investor,
    instruments: dict[str, Instrument],
) -> dict[str, Any]:
    """Portfolio + immutable snapshot + holdings for one demo investor."""
    path = SYNTHETIC_DIR / spec["csv"]
    if not path.exists():
        raise FileNotFoundError(f"Synthetic data file missing: {path}")
    rows = list(read_holdings_csv(path))

    portfolio_id = sid("portfolio", spec["client_code"])
    portfolio = await db.get(Portfolio, portfolio_id)
    if portfolio is None:
        portfolio = Portfolio(
            id=portfolio_id,
            investor_id=investor.id,
            name=spec["portfolio_name"],
            base_currency="INR",
            source=PortfolioSource.SEED,
            is_primary=True,
        )
        db.add(portfolio)
        await db.flush()
    else:
        portfolio.investor_id = investor.id
        portfolio.name = spec["portfolio_name"]
        portfolio.is_primary = True

    as_of = max(_parse_date(row["price_date"]) for row in rows)

    total_current = total_invested = cash_balance = ZERO
    computed: list[tuple[dict[str, Any], dict[str, Any], Instrument]] = []
    for row in rows:
        key = instrument_key(row.get("isin"), row["name"])
        instrument = instruments.get(key)
        if instrument is None:
            instrument = (
                await db.execute(select(Instrument).where(Instrument.id == sid("instrument", key)))
            ).scalars().first()
        if instrument is None:
            raise LookupError(
                f"{spec['client_code']}: instrument '{key}' is not in the master. "
                "Run seeds.seed_instruments first."
            )
        values = _holding_values(row)
        total_current += values["current_value"]
        total_invested += values["invested_value"]
        if str(row["instrument_type"]) == "cash":
            cash_balance += values["current_value"]
        computed.append((row, values, instrument))

    snapshot_id = sid("snapshot", f"{spec['client_code']}:{as_of.isoformat()}")
    snapshot = await db.get(PortfolioSnapshot, snapshot_id)
    unchanged = (
        snapshot is not None
        and snapshot.holdings_count == len(computed)
        and dec(snapshot.total_current_value) == total_current
        and snapshot.is_latest
    )

    if snapshot is None:
        # Snapshots are immutable: demote whatever was live before inserting.
        for previous in (
            await db.execute(
                select(PortfolioSnapshot).where(
                    PortfolioSnapshot.portfolio_id == portfolio.id,
                    PortfolioSnapshot.is_latest.is_(True),
                )
            )
        ).scalars().all():
            previous.is_latest = False
        await db.flush()
        snapshot = PortfolioSnapshot(id=snapshot_id, portfolio_id=portfolio.id, as_of_date=as_of)
        db.add(snapshot)

    snapshot.as_of_date = as_of
    snapshot.total_current_value = total_current
    snapshot.total_invested_value = total_invested
    snapshot.total_unrealised_gain = total_current - total_invested
    snapshot.cash_balance = cash_balance
    snapshot.holdings_count = len(computed)
    snapshot.is_latest = True
    await db.flush()

    if not unchanged:
        await db.execute(delete(Holding).where(Holding.snapshot_id == snapshot.id))
        await db.flush()
        for row, values, instrument in computed:
            weight = (
                (values["current_value"] / total_current * Decimal(100)).quantize(Decimal("0.0001"))
                if total_current > ZERO
                else ZERO
            )
            db.add(
                Holding(
                    id=sid(
                        "holding",
                        f"{spec['client_code']}:{instrument_key(row.get('isin'), row['name'])}",
                    ),
                    snapshot_id=snapshot.id,
                    instrument_id=instrument.id,
                    folio_number=row.get("folio_number"),
                    units=values["units"],
                    avg_cost_price=values["avg_cost_price"],
                    current_price=values["current_price"],
                    price_date=_parse_date(row["price_date"]),
                    invested_value=values["invested_value"],
                    current_value=values["current_value"],
                    unrealised_gain=values["unrealised_gain"],
                    absolute_return_pct=values["absolute_return_pct"],
                    weight_pct=weight,
                    holding_since=_parse_date(row.get("holding_since")),
                )
            )
        await db.flush()

    return {
        "portfolio": portfolio,
        "snapshot": snapshot,
        "total_current_value": total_current,
        "holdings_count": len(computed),
        "cash_balance": cash_balance,
    }


async def seed_demo_investors(
    db: AsyncSession,
    users: dict[str, User],
    models: dict[str, ModelPortfolio],
    instruments: dict[str, Instrument],
) -> list[dict[str, Any]]:
    """Investors, their portfolios and one immutable snapshot each."""
    step("Seeding demo investors and their portfolios")
    results: list[dict[str, Any]] = []

    for spec in DEMO_INVESTORS:
        advisor = users[spec["advisor"]]
        model = models.get(str(spec["risk_category"].value))

        investor_id = sid("investor", spec["client_code"])
        investor = await db.get(Investor, investor_id)
        if investor is None:
            investor = (
                await db.execute(
                    select(Investor).where(Investor.client_code == spec["client_code"])
                )
            ).scalars().first()
        if investor is None:
            investor = Investor(id=investor_id, client_code=spec["client_code"])
            db.add(investor)

        investor.advisor_id = advisor.id
        investor.full_name = spec["full_name"]
        investor.email = spec["email"]
        investor.phone = spec["phone"]
        investor.age_band = spec["age_band"]
        investor.risk_category = spec["risk_category"]
        investor.investment_objective = spec["investment_objective"]
        investor.segment = spec["segment"]
        investor.model_portfolio_id = model.id if model is not None else None
        investor.investment_horizon_years = spec["investment_horizon_years"]
        investor.kyc_status = KycStatus.VERIFIED
        investor.is_active = True
        await db.flush()

        outcome = await _seed_portfolio(db, spec, investor, instruments)
        matches_spec = (
            outcome["total_current_value"] == spec["expected_value"]
            and outcome["holdings_count"] == spec["expected_holdings"]
        )
        results.append({**spec, **outcome, "investor": investor, "matches_spec": matches_spec})

        mark = "OK " if matches_spec else "!! "
        detail(
            f"{mark}{spec['client_code']:<16} {spec['full_name']:<18} "
            f"{str(spec['risk_category'].value):<12} "
            f"{rupees(outcome['total_current_value']):>16}  "
            f"{outcome['holdings_count']:>2} holdings  "
            f"cash {rupees(outcome['cash_balance']):>12}  "
            f"advisor: {advisor.full_name}"
        )
        if not matches_spec:
            detail(
                f"   expected {rupees(spec['expected_value'])} / "
                f"{spec['expected_holdings']} holdings per data/synthetic/README.md"
            )

    return results


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------
def print_credentials() -> None:
    banner("Demo logins")
    for spec in USER_SPECS:
        role = str(spec["role"].value)
        note = ""
        if spec["profile"]:
            note = (
                " (threshold override delegated)"
                if spec["profile"]["can_override_thresholds"]
                else " (no threshold delegation)"
            )
        print(
            f"  {role:<8} {spec['email']:<28} {DEMO_PASSWORDS[spec['email']]:<16}"
            f"{spec['full_name']}{note}"
        )


async def _main() -> None:
    from seeds.seed_instruments import seed_instruments
    from seeds.seed_models import seed_model_portfolios

    async with seed_session() as db:
        users = await seed_users(db)
        models = await seed_model_portfolios(db, users["admin"].id)
        instruments = await seed_instruments(db)
        await seed_demo_investors(db, users, models, instruments)
    print_credentials()


def main() -> None:
    asyncio.run(_main())


if __name__ == "__main__":
    sys.exit(main())
