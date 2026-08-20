"""Portfolio / snapshot / holding queries.

Snapshots are immutable (docs/architecture.md 7): new data is a new snapshot and
the previous one is demoted, never edited.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Sequence
from uuid import UUID

from sqlalchemy import and_, func, or_, select, update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.constants import MetricDimension, PortfolioSource
from app.core.exceptions import NotFoundError
from app.models.analysis import PortfolioMetric
from app.models.instrument import FundHolding, Instrument
from app.models.investor import Investor
from app.models.portfolio import Holding, Portfolio, PortfolioSnapshot
from app.repositories.investor_repo import is_admin

DEFAULT_PORTFOLIO_NAME = "Primary Portfolio"


async def get_scoped(db: AsyncSession, portfolio_id: UUID, user: Any) -> Portfolio:
    """Load a portfolio only if the caller may see the investor behind it."""
    stmt = (
        select(Portfolio)
        .options(selectinload(Portfolio.investor))
        .where(Portfolio.id == portfolio_id)
    )
    portfolio = (await db.execute(stmt)).scalar_one_or_none()
    if portfolio is None or (
        not is_admin(user) and portfolio.investor.advisor_id != user.id
    ):
        raise NotFoundError(f"Portfolio {portfolio_id} not found")
    return portfolio


async def list_for_investor(db: AsyncSession, investor_id: UUID) -> list[Portfolio]:
    stmt = (
        select(Portfolio)
        .where(Portfolio.investor_id == investor_id)
        .order_by(Portfolio.is_primary.desc(), Portfolio.created_at.asc())
    )
    return list((await db.execute(stmt)).scalars().all())


async def get_or_create_primary(
    db: AsyncSession,
    investor: Investor,
    *,
    name: str = DEFAULT_PORTFOLIO_NAME,
    source: PortfolioSource = PortfolioSource.CAS_UPLOAD,
) -> Portfolio:
    existing = await list_for_investor(db, investor.id)
    for portfolio in existing:
        if portfolio.is_primary:
            return portfolio
    if existing:
        return existing[0]
    portfolio = Portfolio(
        investor_id=investor.id,
        name=name,
        base_currency="INR",
        source=source,
        is_primary=True,
    )
    db.add(portfolio)
    await db.flush()
    return portfolio


# ---------------------------------------------------------------------------
# Snapshots
# ---------------------------------------------------------------------------
async def latest_snapshot(db: AsyncSession, portfolio_id: UUID) -> PortfolioSnapshot | None:
    stmt = (
        select(PortfolioSnapshot)
        .where(
            PortfolioSnapshot.portfolio_id == portfolio_id,
            PortfolioSnapshot.is_latest.is_(True),
        )
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def latest_snapshot_for_investor(
    db: AsyncSession, investor_id: UUID
) -> PortfolioSnapshot | None:
    """The primary portfolio's live snapshot, else any live snapshot."""
    stmt = (
        select(PortfolioSnapshot)
        .join(Portfolio, Portfolio.id == PortfolioSnapshot.portfolio_id)
        .where(
            Portfolio.investor_id == investor_id,
            PortfolioSnapshot.is_latest.is_(True),
        )
        .order_by(Portfolio.is_primary.desc(), PortfolioSnapshot.as_of_date.desc())
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def list_snapshots(db: AsyncSession, portfolio_id: UUID) -> list[PortfolioSnapshot]:
    stmt = (
        select(PortfolioSnapshot)
        .where(PortfolioSnapshot.portfolio_id == portfolio_id)
        .order_by(PortfolioSnapshot.as_of_date.desc(), PortfolioSnapshot.created_at.desc())
    )
    return list((await db.execute(stmt)).scalars().all())


async def get_snapshot(db: AsyncSession, snapshot_id: UUID) -> PortfolioSnapshot | None:
    return await db.get(PortfolioSnapshot, snapshot_id)


async def demote_latest(db: AsyncSession, portfolio_id: UUID) -> None:
    """Clear ``is_latest`` before inserting a new snapshot.

    A partial unique index enforces one live snapshot per portfolio, so this must
    be flushed before the insert.
    """
    await db.execute(
        sa_update(PortfolioSnapshot)
        .where(
            PortfolioSnapshot.portfolio_id == portfolio_id,
            PortfolioSnapshot.is_latest.is_(True),
        )
        .values(is_latest=False)
    )
    await db.flush()


async def create_snapshot(
    db: AsyncSession,
    *,
    portfolio_id: UUID,
    as_of_date: date,
    totals: dict[str, Any],
    ingestion_job_id: UUID | None = None,
) -> PortfolioSnapshot:
    await demote_latest(db, portfolio_id)
    snapshot = PortfolioSnapshot(
        portfolio_id=portfolio_id,
        ingestion_job_id=ingestion_job_id,
        as_of_date=as_of_date,
        is_latest=True,
        **totals,
    )
    db.add(snapshot)
    await db.flush()
    return snapshot


# ---------------------------------------------------------------------------
# Holdings
# ---------------------------------------------------------------------------
async def holdings_for_snapshot(
    db: AsyncSession, snapshot_id: UUID
) -> list[Holding]:
    stmt = (
        select(Holding)
        .options(selectinload(Holding.instrument))
        .where(Holding.snapshot_id == snapshot_id)
        .order_by(Holding.current_value.desc())
    )
    return list((await db.execute(stmt)).scalars().unique().all())


async def paged_holdings(
    db: AsyncSession,
    snapshot_id: UUID,
    *,
    offset: int = 0,
    limit: int = 50,
    asset_class: str | None = None,
    search: str | None = None,
) -> tuple[list[Holding], int]:
    stmt = (
        select(Holding)
        .options(selectinload(Holding.instrument))
        .join(Instrument, Instrument.id == Holding.instrument_id)
        .where(Holding.snapshot_id == snapshot_id)
    )
    if asset_class:
        # The per-holding override wins; otherwise fall back to the instrument.
        stmt = stmt.where(
            or_(
                Holding.asset_class_override == asset_class,
                and_(
                    Holding.asset_class_override.is_(None),
                    Instrument.asset_class == asset_class,
                ),
            )
        )
    if search:
        pattern = f"%{search.strip().lower()}%"
        stmt = stmt.where(func.lower(Instrument.name).like(pattern))

    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total = (await db.execute(count_stmt)).scalar_one()

    stmt = stmt.order_by(Holding.current_value.desc()).offset(offset).limit(limit)
    rows = list((await db.execute(stmt)).scalars().unique().all())
    return rows, int(total)


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------
async def metrics_for_snapshot(
    db: AsyncSession, snapshot_id: UUID, dimension_type: str | None = None
) -> list[PortfolioMetric]:
    stmt = select(PortfolioMetric).where(PortfolioMetric.snapshot_id == snapshot_id)
    if dimension_type:
        stmt = stmt.where(PortfolioMetric.dimension_type == dimension_type)
    stmt = stmt.order_by(PortfolioMetric.current_value.desc())
    return list((await db.execute(stmt)).scalars().all())


async def upsert_metrics(
    db: AsyncSession, snapshot_id: UUID, slices: Sequence[Any]
) -> int:
    """Upsert on the ``(snapshot_id, dimension_type, dimension_value)`` unique key.

    Re-running analysis on the same snapshot must refresh the cached aggregate
    rather than collide with it.
    """
    existing = {
        (m.dimension_type.value if hasattr(m.dimension_type, "value") else str(m.dimension_type),
         m.dimension_value): m
        for m in await metrics_for_snapshot(db, snapshot_id)
    }
    seen: set[tuple[str, str]] = set()
    for item in slices:
        key = (str(item.dimension_type), str(item.dimension_value)[:200])
        seen.add(key)
        row = existing.get(key)
        if row is None:
            db.add(
                PortfolioMetric(
                    snapshot_id=snapshot_id,
                    dimension_type=MetricDimension(key[0]),
                    dimension_value=key[1],
                    invested_value=item.invested_value,
                    current_value=item.current_value,
                    weight_pct=item.weight_pct,
                    holdings_count=item.holdings_count,
                )
            )
        else:
            row.invested_value = item.invested_value
            row.current_value = item.current_value
            row.weight_pct = item.weight_pct
            row.holdings_count = item.holdings_count
    # Slices that no longer exist (a holding was removed) must not linger.
    for key, row in existing.items():
        if key not in seen:
            await db.delete(row)
    await db.flush()
    return len(seen)


# ---------------------------------------------------------------------------
# Fund look-through
# ---------------------------------------------------------------------------
async def fund_constituents(
    db: AsyncSession, fund_instrument_ids: Sequence[UUID]
) -> list[FundHolding]:
    if not fund_instrument_ids:
        return []
    stmt = (
        select(FundHolding)
        .where(FundHolding.fund_instrument_id.in_(list(fund_instrument_ids)))
        .order_by(FundHolding.fund_instrument_id, FundHolding.weight_pct.desc())
    )
    return list((await db.execute(stmt)).scalars().all())
