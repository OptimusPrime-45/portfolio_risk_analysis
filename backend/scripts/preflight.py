"""
Pre-demo preflight check.

    python -m scripts.preflight

Runs every check that can fail silently between a clean database and a working
demo, and reports each one as PASS or FAIL with what to do about it. Exits
non-zero if anything is wrong, so it can gate a start script.

WHY THIS EXISTS: ten tickets were built and unit-tested without a database ever
being available. Every layer works in isolation. This is the script that finds
out whether they work together - and it says WHICH layer failed rather than
leaving someone reading a stack trace five minutes before a demo.
"""

import asyncio
import sys
from decimal import Decimal
from typing import Callable, List, Tuple

RESET = "\033[0m"
RED = "\033[31m"
GREEN = "\033[32m"
YELLOW = "\033[33m"

results: List[Tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str = "") -> bool:
    results.append((name, ok, detail))
    mark = f"{GREEN}PASS{RESET}" if ok else f"{RED}FAIL{RESET}"
    print(f"  [{mark}] {name}")
    if detail:
        print(f"         {detail}")
    return ok


# ---------------------------------------------------------------------------
# 1. Configuration
# ---------------------------------------------------------------------------

def check_settings() -> bool:
    try:
        from app.core.config import settings
    except Exception as exc:  # noqa: BLE001
        return record(
            "Settings load",
            False,
            f"{type(exc).__name__}: {exc}\n"
            f"         Copy .env.example to .env and fill in DATABASE_URL and JWT_SECRET_KEY.",
        )

    ok = record("Settings load", True, f"env={settings.app_env}")
    record("CORS origins configured", bool(settings.cors_origin_list),
           f"{settings.cors_origin_list}")
    return ok


# ---------------------------------------------------------------------------
# 2. Dependencies actually installed
# ---------------------------------------------------------------------------

def check_dependencies() -> bool:
    required = [
        ("numpy", "the scenario engine"),
        ("asyncpg", "the database driver"),
        ("passlib", "password hashing"),
        ("jose", "JWT signing"),
        ("email_validator", "pydantic EmailStr"),
        ("alembic", "migrations"),
    ]
    missing = []
    for module, purpose in required:
        try:
            __import__(module)
        except ImportError:
            missing.append(f"{module} ({purpose})")

    return record(
        "Declared dependencies installed",
        not missing,
        "" if not missing else
        f"Missing: {', '.join(missing)}\n         Run: pip install -r requirements.txt",
    )


# ---------------------------------------------------------------------------
# 3. Pure engine - works with no database at all
# ---------------------------------------------------------------------------

def check_engine() -> bool:
    try:
        import app.engine.rules  # noqa: F401
        from app.engine.rules.registry import get_all_rules

        codes = set(get_all_rules().keys())
        expected = {
            "SECTOR_CONCENTRATION",
            "IDLE_CASH",
            "SINGLE_STOCK_CONCENTRATION",
            "ASSET_ALLOCATION_MISMATCH",
        }
        if codes != expected:
            return record("Rule plugins registered", False,
                          f"Expected {sorted(expected)}, got {sorted(codes)}")
        record("Rule plugins registered", True, f"{len(codes)} rules")

        from app.engine.scenario.assumptions import default_assumptions
        from app.engine.scenario.process import WealthProcess
        from app.engine.scenario.projection import project_analytic

        process = WealthProcess.from_weights({"equity": 0.6, "debt": 0.4}, default_assumptions())
        projection = project_analytic(
            process, Decimal("2000000"), [Decimal("200000")] * 15, Decimal("12000000")
        )
        return record(
            "Scenario engine produces a projection",
            Decimal("0") <= projection.probability <= Decimal("1"),
            f"P(goal)={projection.probability}",
        )
    except Exception as exc:  # noqa: BLE001
        return record("Scenario engine", False, f"{type(exc).__name__}: {exc}")


# ---------------------------------------------------------------------------
# 4. Seed data produces the mandated demo figures
# ---------------------------------------------------------------------------

def check_demo_scenarios() -> bool:
    """
    The five figures the brief specifies, checked WITHOUT a database.

    If these drift, the demo contradicts its own script - so this runs even when
    Postgres is unreachable.
    """
    try:
        sys.path.insert(0, "tests/unit")
        from tests.unit.test_seed_data import finding_for  # type: ignore
        from seeds import demo_data as dd

        expectations = [
            ("Scenario 1 sector concentration", "DEMO-MOD-01",
             "SECTOR_CONCENTRATION", "Financial Services", Decimal("240000.00")),
            ("Scenario 2 idle cash", "DEMO-MOD-02",
             "IDLE_CASH", "cash", Decimal("220000.00")),
            ("Scenario 3 allocation mismatch", "DEMO-CONS-01",
             "ASSET_ALLOCATION_MISMATCH", "equity", Decimal("660000.00")),
            ("Scenario 4 single holding", "DEMO-MOD-03",
             "SINGLE_STOCK_CONCENTRATION", "Reliance Industries Ltd", Decimal("320000.00")),
        ]

        all_ok = True
        for label, code, rule, dimension, expected in expectations:
            investor = dd.DEMO_INVESTORS_BY_CODE[code]
            finding = finding_for(investor, rule, dimension)
            ok = finding.affected_amount == expected
            all_ok &= record(label, ok,
                             f"{finding.affected_amount} (expected {expected})" if not ok
                             else f"Rs.{finding.affected_amount}")
        return bool(all_ok)
    except Exception as exc:  # noqa: BLE001
        return record("Demo scenario figures", False, f"{type(exc).__name__}: {exc}")


# ---------------------------------------------------------------------------
# 5. Database
# ---------------------------------------------------------------------------

async def check_database() -> bool:
    try:
        from sqlalchemy import func, select, text

        from app.db.session import AsyncSessionLocal
    except Exception as exc:  # noqa: BLE001
        return record("Database module import", False, f"{type(exc).__name__}: {exc}")

    try:
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT 1"))
            record("Database reachable", True)

            # Migration head
            try:
                current = (await db.execute(
                    text("SELECT version_num FROM alembic_version")
                )).scalar_one_or_none()
            except Exception:
                return record(
                    "Migrations applied", False,
                    "No alembic_version table. Run: alembic upgrade head",
                )

            from alembic.config import Config
            from alembic.script import ScriptDirectory

            head = ScriptDirectory.from_config(Config("alembic.ini")).get_heads()[0]
            if current != head:
                return record("Migrations applied", False,
                              f"At {current}, head is {head}. Run: alembic upgrade head")
            record("Migrations applied", True, f"at {head}")

            # Seed presence
            from app.models.assumption import AssumptionSet
            from app.models.config import RuleDefinition
            from app.models.goal import Goal
            from app.models.instrument import Instrument
            from app.models.investor import Investor

            async def count(model) -> int:
                return (await db.execute(select(func.count()).select_from(model))).scalar_one()

            counts = {
                "instruments": await count(Instrument),
                "rule definitions": await count(RuleDefinition),
                "investors": await count(Investor),
                "goals": await count(Goal),
                "assumption sets": await count(AssumptionSet),
            }
            empty = [name for name, value in counts.items() if value == 0]
            if empty:
                return record("Seed data present", False,
                              f"Empty: {', '.join(empty)}\n"
                              f"         Run: python -m seeds.seed_all")
            record("Seed data present", True,
                   ", ".join(f"{v} {k}" for k, v in counts.items()))

            active = (await db.execute(
                select(func.count()).select_from(AssumptionSet)
                .where(AssumptionSet.is_active.is_(True))
            )).scalar_one()
            record("Exactly one active assumption set", active == 1, f"{active} active")

            from app.models.analysis import AnalysisRun
            from app.models.projection import GoalProjection

            runs = await count(AnalysisRun)
            projections = await count(GoalProjection)
            record(
                "Analysis has been run", runs > 0,
                f"{runs} runs, {projections} projections"
                if runs else "No analysis runs. POST /api/v1/batch/analyse or use the UI.",
            )
            if runs and projections == 0:
                record("Projections produced", False,
                       "Runs exist but no goal projections - check projection_status on the runs.")

        return True
    except Exception as exc:  # noqa: BLE001
        return record(
            "Database reachable", False,
            f"{type(exc).__name__}: {exc}\n"
            f"         Check DATABASE_URL in .env and that Postgres is running.",
        )


# ---------------------------------------------------------------------------

def main() -> int:
    print("\nPreflight check\n" + "=" * 60)

    print("\nConfiguration")
    settings_ok = check_settings()
    check_dependencies()

    print("\nPure engine (no database required)")
    check_engine()
    check_demo_scenarios()

    print("\nDatabase")
    if settings_ok:
        asyncio.run(check_database())
    else:
        record("Database checks", False, "Skipped - settings did not load.")

    failed = [name for name, ok, _ in results if not ok]
    print("\n" + "=" * 60)
    if failed:
        print(f"{RED}{len(failed)} check(s) failed:{RESET}")
        for name in failed:
            print(f"  - {name}")
        print(f"\n{YELLOW}Fix these before demoing.{RESET}\n")
        return 1

    print(f"{GREEN}All {len(results)} checks passed. Ready to demo.{RESET}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
