"""Integration-test fixtures.

These talk to the live Neon database, which is shared with the seeding agent, so
everything here is **get-or-create on globals** (rule catalogue, severity bands,
model portfolios) and **uniquely suffixed on per-test rows** (users, investors).
A test run therefore never collides with seeded data and never depends on it.

Teardown deletes the rows this session created, in FK order: the governance
tables use ``ON DELETE RESTRICT`` on purpose, so a user cannot be removed until
the work they did is gone.
"""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import (
    AgeBand,
    AssetClass,
    RiskCategory,
    Role,
    ScopeType,
    Segment,
)
from app.core.security import hash_password
from app.db.session import AsyncSessionLocal
from app.engine.defaults import (
    DEFAULT_SCORING_WEIGHTS,
    DEFAULT_SEVERITY_BANDS,
    MODEL_ALLOCATIONS,
    RULE_DEFINITIONS,
    default_rule_rows,
)
from app.engine.explain.templates import template_pair
from app.main import app
from app.models.analysis import AnalysisRun
from app.models.audit import AuditLog
from app.models.batch import BatchRun, IngestionJob
from app.models.bonus import Report, Simulation
from app.models.config import (
    ModelAllocation,
    ModelPortfolio,
    RuleConfig,
    RuleDefinition,
    ScoringSettings,
    SeverityBand,
)
from app.models.investor import Investor
from app.models.user import AdvisorProfile, User

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "synthetic"
PASSWORD = "test-password-123"
#: bcrypt is deliberately slow. Every fixture user shares one password, so hash
#: it once per process instead of three times per test.
PASSWORD_HASH = hash_password(PASSWORD)

_catalogue_ready = False


def uid() -> str:
    return uuid.uuid4().hex[:10]


# ---------------------------------------------------------------------------
# Session
# ---------------------------------------------------------------------------
@pytest_asyncio.fixture(autouse=True)
async def _dispose_engine():
    """Return pooled connections to the OS before the test's event loop dies.

    The async engine is a module-level singleton while pytest-asyncio gives each
    test a fresh loop; a connection pooled on loop A and reused on loop B raises
    ``Event loop is closed``. Disposing at the end of every test (autouse, so it
    finalises last) keeps the singleton but never lets a connection outlive its
    loop.
    """
    yield
    from app.db.session import engine

    await engine.dispose()


@pytest_asyncio.fixture
async def db() -> AsyncSession:
    async with AsyncSessionLocal() as session:
        yield session


# ---------------------------------------------------------------------------
# Global configuration (get-or-create, never deleted)
# ---------------------------------------------------------------------------
async def _ensure_catalogue(db: AsyncSession, creator_id: uuid.UUID) -> None:
    """Idempotent; the round trips are only paid once per pytest process."""
    global _catalogue_ready
    if _catalogue_ready:
        return

    # -- severity bands ---------------------------------------------------
    existing_bands = {
        (b.name.value if hasattr(b.name, "value") else str(b.name))
        for b in (await db.execute(select(SeverityBand))).scalars().all()
    }
    for band in DEFAULT_SEVERITY_BANDS:
        if band.name.value in existing_bands:
            continue
        db.add(
            SeverityBand(
                name=band.name,
                min_score=band.min_score,
                max_score=band.max_score,
                health_deduction=band.health_deduction,
                colour_token=band.colour_token,
                sort_order=band.sort_order,
            )
        )

    # -- scoring settings --------------------------------------------------
    has_scoring = (
        await db.execute(
            select(ScoringSettings).where(
                ScoringSettings.scope_type == ScopeType.GLOBAL,
                ScoringSettings.is_active.is_(True),
            )
        )
    ).scalar_one_or_none()
    if has_scoring is None:
        db.add(
            ScoringSettings(
                scope_type=ScopeType.GLOBAL,
                weight_breach=Decimal(str(DEFAULT_SCORING_WEIGHTS["weight_breach"])),
                weight_amount=Decimal(str(DEFAULT_SCORING_WEIGHTS["weight_amount"])),
                weight_rule=Decimal(str(DEFAULT_SCORING_WEIGHTS["weight_rule"])),
                amount_normalisation_cap=Decimal(
                    str(DEFAULT_SCORING_WEIGHTS["amount_normalisation_cap"])
                ),
                health_formula_version="v1",
                is_active=True,
            )
        )

    # -- rule definitions --------------------------------------------------
    definitions = {
        d.code: d for d in (await db.execute(select(RuleDefinition))).scalars().all()
    }
    for code, spec in RULE_DEFINITIONS.items():
        if code in definitions:
            continue
        explanation, action = template_pair(code)
        row = RuleDefinition(
            code=code,
            name=spec["name"],
            description=spec.get("description"),
            insight_type=spec["insight_type"],
            dimension=spec["dimension"],
            default_params_json=spec["default_params_json"],
            param_schema_json=spec.get("param_schema_json", {}),
            explanation_template=explanation,
            action_template=action,
            default_priority_weight=spec["default_priority_weight"],
            is_system=True,
            is_active=True,
        )
        db.add(row)
        definitions[code] = row
    await db.flush()

    # -- rule configs ------------------------------------------------------
    existing_configs = {
        (c.rule_definition_id, str(c.scope_type), c.scope_ref_key)
        for c in (await db.execute(select(RuleConfig))).scalars().all()
    }
    for row in default_rule_rows():
        definition = definitions.get(row["rule_code"])
        if definition is None:
            continue
        key = (definition.id, row["scope_type"], row["scope_ref_key"])
        if key in existing_configs:
            continue
        db.add(
            RuleConfig(
                rule_definition_id=definition.id,
                scope_type=ScopeType(row["scope_type"]),
                scope_ref_key=row["scope_ref_key"],
                scope_ref_id=None,
                params_json=row["params"],
                priority_weight=row["priority_weight"],
                min_opportunity_amount=(
                    Decimal(row["min_opportunity_amount"])
                    if row["min_opportunity_amount"]
                    else None
                ),
                is_enabled=True if row["is_enabled"] is None else row["is_enabled"],
                version=row["version"],
                created_by=creator_id,
            )
        )
        existing_configs.add(key)

    # -- model portfolios --------------------------------------------------
    for risk_category, bands in MODEL_ALLOCATIONS.items():
        found = (
            await db.execute(
                select(ModelPortfolio).where(
                    ModelPortfolio.risk_category == risk_category,
                    ModelPortfolio.is_active.is_(True),
                )
            )
        ).scalars().first()
        if found is not None:
            continue
        model = ModelPortfolio(
            name=f"{str(risk_category).title()} model v1",
            risk_category=RiskCategory(str(risk_category)),
            description="Seeded by the integration-test fixtures",
            version=1,
            is_active=True,
            created_by=creator_id,
        )
        db.add(model)
        await db.flush()
        for asset_class, band in bands.items():
            db.add(
                ModelAllocation(
                    model_portfolio_id=model.id,
                    asset_class=AssetClass(str(asset_class)),
                    min_pct=Decimal(str(band["min"])),
                    target_pct=Decimal(str(band["target"])),
                    max_pct=Decimal(str(band["max"])),
                )
            )
    await db.commit()
    _catalogue_ready = True


# ---------------------------------------------------------------------------
# Users and investors
# ---------------------------------------------------------------------------
async def _make_user(
    db: AsyncSession, role: Role, *, can_override: bool = False
) -> User:
    suffix = uid()
    user = User(
        email=f"{role.value}-{suffix}@example.com",
        password_hash=PASSWORD_HASH,
        full_name=f"Test {role.value.title()} {suffix[:4]}",
        role=role,
        is_active=True,
    )
    db.add(user)
    await db.flush()
    if role is Role.ADVISOR:
        db.add(
            AdvisorProfile(
                user_id=user.id,
                employee_code=f"EMP-{suffix[:6].upper()}",
                branch="Test Branch",
                can_override_thresholds=can_override,
            )
        )
    await db.flush()
    return user


async def _make_investor(
    db: AsyncSession,
    advisor: User,
    *,
    risk_category: RiskCategory = RiskCategory.MODERATE,
    segment: Segment = Segment.AFFLUENT,
    name: str | None = None,
) -> Investor:
    suffix = uid()
    model = (
        await db.execute(
            select(ModelPortfolio).where(
                ModelPortfolio.risk_category == risk_category,
                ModelPortfolio.is_active.is_(True),
            )
        )
    ).scalars().first()
    investor = Investor(
        advisor_id=advisor.id,
        client_code=f"TEST-{suffix.upper()}",
        full_name=name or f"Ramesh Test {suffix[:4]}",
        email=f"client-{suffix}@example.com",
        age_band=AgeBand.B45_60,
        risk_category=risk_category,
        segment=segment,
        model_portfolio_id=model.id if model else None,
        investment_horizon_years=10,
        is_active=True,
    )
    db.add(investor)
    await db.flush()
    return investor


class Fixture:
    """The handful of rows one test needs, plus the ids to clean up afterwards."""

    def __init__(self) -> None:
        self.user_ids: list[uuid.UUID] = []
        self.investor_ids: list[uuid.UUID] = []
        self.admin: User | None = None
        self.advisor: User | None = None
        self.other_advisor: User | None = None
        self.investor: Investor | None = None
        self.other_investor: Investor | None = None


@pytest_asyncio.fixture
async def fx(db: AsyncSession) -> Fixture:
    data = Fixture()
    data.admin = await _make_user(db, Role.ADMIN)
    await db.commit()
    await _ensure_catalogue(db, data.admin.id)

    data.advisor = await _make_user(db, Role.ADVISOR, can_override=True)
    data.other_advisor = await _make_user(db, Role.ADVISOR)
    await db.commit()

    data.investor = await _make_investor(db, data.advisor)
    data.other_investor = await _make_investor(db, data.other_advisor)
    await db.commit()

    data.user_ids = [data.admin.id, data.advisor.id, data.other_advisor.id]
    data.investor_ids = [data.investor.id, data.other_investor.id]

    yield data

    await _cleanup(db, data)


async def _cleanup(db: AsyncSession, data: Fixture) -> None:
    try:
        await db.rollback()
        # Governance FKs are RESTRICT: remove the work before the worker.
        await db.execute(delete(Report).where(Report.generated_by.in_(data.user_ids)))
        await db.execute(
            delete(Simulation).where(Simulation.created_by.in_(data.user_ids))
        )
        await db.execute(
            delete(AnalysisRun).where(AnalysisRun.triggered_by.in_(data.user_ids))
        )
        await db.execute(
            delete(IngestionJob).where(IngestionJob.uploaded_by.in_(data.user_ids))
        )
        await db.execute(
            delete(BatchRun).where(BatchRun.initiated_by.in_(data.user_ids))
        )
        await db.execute(delete(Investor).where(Investor.id.in_(data.investor_ids)))
        await db.execute(
            delete(AuditLog).where(AuditLog.actor_user_id.in_(data.user_ids))
        )
        await db.execute(delete(User).where(User.id.in_(data.user_ids)))
        await db.commit()
    except Exception:  # pragma: no cover - best-effort teardown
        await db.rollback()


# ---------------------------------------------------------------------------
# HTTP client
# ---------------------------------------------------------------------------
@pytest_asyncio.fixture
async def client() -> AsyncClient:
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test/api/v1"
    ) as http_client:
        yield http_client


async def login(client: AsyncClient, user: User) -> str:
    response = await client.post(
        "/auth/login", json={"email": user.email, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def advisor_token(client: AsyncClient, fx: Fixture) -> str:
    return await login(client, fx.advisor)


@pytest_asyncio.fixture
async def admin_token(client: AsyncClient, fx: Fixture) -> str:
    return await login(client, fx.admin)


@pytest_asyncio.fixture
async def other_advisor_token(client: AsyncClient, fx: Fixture) -> str:
    return await login(client, fx.other_advisor)


# ---------------------------------------------------------------------------
# Upload helper
# ---------------------------------------------------------------------------
def csv_bytes(name: str) -> bytes:
    return (DATA_DIR / name).read_bytes()


async def upload(
    client: AsyncClient,
    token: str,
    investor_id: uuid.UUID,
    filename: str,
    *,
    analyse: bool = False,
    as_of: date | None = None,
) -> dict[str, Any]:
    files = {"file": (filename, csv_bytes(filename), "text/csv")}
    data: dict[str, Any] = {"analyse": str(analyse).lower()}
    if as_of is not None:
        data["as_of_date"] = as_of.isoformat()
    response = await client.post(
        f"/investors/{investor_id}/portfolios/upload",
        files=files,
        data=data,
        headers=auth(token),
    )
    assert response.status_code in (200, 201), response.text
    return response.json()
