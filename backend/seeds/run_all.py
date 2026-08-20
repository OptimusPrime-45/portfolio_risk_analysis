"""One-command demo reset: ``python -m seeds.run_all --reset``.

Order matters and is fixed here::

    users -> model portfolios -> rules & scoped configs -> instruments -> investors

Users come first because ``model_portfolios.created_by`` and
``rule_configs.created_by`` are non-nullable; instruments come before investors
because a holding cannot reference an instrument that does not exist yet.

Running this twice must leave the database in the same state - README Phase 8
requires the demo to run end to end twice from clean without manual
intervention. Two things make that true:

* every seeded row is keyed by a **UUID5** of its natural key, so a re-run
  updates the same row rather than inserting a twin;
* the threshold seeder compares before it writes, so an unchanged config is left
  alone instead of gaining a no-op version.

``--reset`` truncates the domain tables first (one ``TRUNCATE ... CASCADE``, so
foreign-key order cannot be got wrong) and leaves ``alembic_version`` untouched.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from seeds import banner, detail, rupees, seed_session, step

__all__ = ["reset_database", "run_all", "verify", "main"]

#: Truncated together in one statement: CASCADE settles the ordering, and doing
#: it in a single call means there is never a window with half the graph gone.
DOMAIN_TABLES: tuple[str, ...] = (
    "insight_actions",
    "insight_holdings",
    "insights",
    "overlap_results",
    "reports",
    "simulations",
    "analysis_runs",
    "portfolio_metrics",
    "holdings",
    "transactions",
    "portfolio_snapshots",
    "portfolios",
    "ingestion_jobs",
    "batch_runs",
    "investors",
    "fund_holdings",
    "instruments",
    "rule_configs",
    "rule_definitions",
    "model_allocations",
    "model_portfolios",
    "severity_bands",
    "scoring_settings",
    "audit_logs",
    "advisor_profiles",
    "users",
)


async def reset_database(db: AsyncSession) -> None:
    """Empty every domain table. ``alembic_version`` is deliberately spared."""
    step("Resetting the database")
    await db.execute(
        text(f"TRUNCATE TABLE {', '.join(DOMAIN_TABLES)} RESTART IDENTITY CASCADE")
    )
    detail(f"{len(DOMAIN_TABLES)} tables truncated (alembic_version untouched)")


async def run_all(reset: bool = False, verify_output: bool = True) -> dict[str, Any]:
    from seeds.seed_demo_investors import (
        print_credentials,
        seed_demo_investors,
        seed_users,
    )
    from seeds.seed_instruments import seed_instruments
    from seeds.seed_models import seed_model_portfolios
    from seeds.seed_rules import seed_rules

    banner("PS-03 demo seed" + (" (full reset)" if reset else " (idempotent update)"))

    async with seed_session() as db:
        if reset:
            await reset_database(db)

        users = await seed_users(db)
        models = await seed_model_portfolios(db, users["admin"].id)
        await seed_rules(db, users["admin"].id)
        instruments = await seed_instruments(db)
        investors = await seed_demo_investors(db, users, models, instruments)

    if verify_output:
        await verify()
    print_credentials()

    banner("Seed complete")
    return {"users": len(users), "models": len(models), "investors": len(investors)}


# ---------------------------------------------------------------------------
# Verification - printed so the demo operator can see the invariants hold
# ---------------------------------------------------------------------------
async def verify() -> None:
    """Re-read the database and prove the numbers the spec asserts.

    Deliberately reads back through the *resolver* rather than the seed's own
    variables: the point is to show that scope precedence produces the intended
    threshold for each investor, and where each key came from.
    """
    from app.engine.config_resolver import resolve_config
    from app.models.audit import AuditLog
    from app.models.config import ModelPortfolio, RuleConfig
    from app.models.instrument import FundHolding, Instrument
    from app.models.investor import Investor
    from app.models.portfolio import Portfolio, PortfolioSnapshot
    from app.services.config_service import (
        build_investor_context,
        load_rule_rows,
        load_scoring_settings,
    )
    from sqlalchemy.orm import selectinload

    from seeds.seed_demo_investors import DEMO_INVESTORS

    banner("Verification")
    expected = {spec["client_code"]: spec for spec in DEMO_INVESTORS}

    async with seed_session() as db:
        counts = {
            "instruments": (await db.execute(select(func.count(Instrument.id)))).scalar_one(),
            "fund_holdings": (await db.execute(select(func.count(FundHolding.id)))).scalar_one(),
            "rule_configs (live)": (
                await db.execute(
                    select(func.count(RuleConfig.id)).where(RuleConfig.superseded_by_id.is_(None))
                )
            ).scalar_one(),
            "rule_configs (all versions)": (
                await db.execute(select(func.count(RuleConfig.id)))
            ).scalar_one(),
            "model_portfolios": (
                await db.execute(select(func.count(ModelPortfolio.id)))
            ).scalar_one(),
            "audit_logs": (await db.execute(select(func.count(AuditLog.id)))).scalar_one(),
        }
        step("Row counts")
        for label, value in counts.items():
            detail(f"{label:<28} {value}")

        scoring = await load_scoring_settings(db)
        investors = list(
            (
                await db.execute(
                    select(Investor)
                    .options(
                        selectinload(Investor.model_portfolio).selectinload(
                            ModelPortfolio.allocations
                        )
                    )
                    .order_by(Investor.client_code)
                )
            )
            .scalars()
            .all()
        )

        step("Demo investors: snapshot totals vs data/synthetic/README.md")
        all_match = True
        for investor in investors:
            snapshot = (
                await db.execute(
                    select(PortfolioSnapshot)
                    .join(Portfolio, Portfolio.id == PortfolioSnapshot.portfolio_id)
                    .where(
                        Portfolio.investor_id == investor.id,
                        PortfolioSnapshot.is_latest.is_(True),
                    )
                )
            ).scalars().first()
            spec = expected.get(investor.client_code)
            if snapshot is None or spec is None:
                detail(f"!! {investor.client_code}: no latest snapshot")
                all_match = False
                continue

            ok = (
                snapshot.total_current_value == spec["expected_value"]
                and snapshot.holdings_count == spec["expected_holdings"]
            )
            all_match = all_match and ok
            detail(
                f"{'OK ' if ok else '!! '}{investor.client_code:<16} "
                f"{rupees(snapshot.total_current_value):>16}  "
                f"{snapshot.holdings_count:>2} holdings  "
                f"(expected {rupees(spec['expected_value'])} / "
                f"{spec['expected_holdings']})"
            )

        step("Resolved thresholds and the scope each key came from")
        for investor in investors:
            ctx = build_investor_context(investor)
            rows = await load_rule_rows(db, investor, investor.advisor_id)
            config = resolve_config(rows, scoring, ctx, advisor_id=investor.advisor_id)

            sector = config.rules.get("SECTOR_CONCENTRATION")
            single = config.rules.get("SINGLE_STOCK_CONCENTRATION")
            idle = config.rules.get("IDLE_CASH")

            detail(
                f"{investor.client_code:<16} risk={str(investor.risk_category.value):<12} "
                f"max_sector_pct={sector.get('max_sector_pct') if sector else '-'} "
                f"[{sector.source_of('max_sector_pct') if sector else '-'}]  "
                f"max_single_instrument_pct="
                f"{single.get('max_single_instrument_pct') if single else '-'} "
                f"[{single.source_of('max_single_instrument_pct') if single else '-'}]"
            )
            detail(
                f"{'':<16} idle_cash_amount={idle.get('idle_cash_amount') if idle else '-'} "
                f"[{idle.source_of('idle_cash_amount') if idle else '-'}]  "
                f"idle_cash_pct={idle.get('idle_cash_pct') if idle else '-'} "
                f"[{idle.source_of('idle_cash_pct') if idle else '-'}]  "
                f"min_opportunity_amount={idle.min_opportunity_amount if idle else '-'}"
            )

        step("Config fingerprint per investor (changes only when a threshold changes)")
        for investor in investors:
            ctx = build_investor_context(investor)
            rows = await load_rule_rows(db, investor, investor.advisor_id)
            config = resolve_config(rows, scoring, ctx, advisor_id=investor.advisor_id)
            detail(f"{investor.client_code:<16} {config.fingerprint[:16]}...")

        if not all_match:
            detail("")
            detail("!! At least one portfolio does not match the spec - see rows marked !!")


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="seeds.run_all",
        description="Seed the PS-03 demo database deterministically.",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Truncate every domain table before seeding (alembic_version is kept).",
    )
    parser.add_argument(
        "--no-verify", action="store_true", help="Skip the verification read-back."
    )
    args = parser.parse_args()

    asyncio.run(run_all(reset=args.reset, verify_output=not args.no_verify))
    return 0


if __name__ == "__main__":
    sys.exit(main())
