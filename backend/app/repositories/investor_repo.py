"""Investor queries, always scoped to the caller's book.

``docs/architecture.md`` 4.7: reaching outside your book is a 404, never a 403,
so one advisor cannot enumerate another's client codes.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Sequence
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.constants import InsightStatus, Role, RunStatus
from app.core.exceptions import ConflictError, NotFoundError
from app.models.analysis import AnalysisRun
from app.models.config import ModelPortfolio
from app.models.insight import Insight
from app.models.investor import Investor
from app.models.portfolio import Portfolio, PortfolioSnapshot
from app.models.user import User


def is_admin(user: Any) -> bool:
    role = getattr(user, "role", None)
    return (role.value if hasattr(role, "value") else str(role)) == Role.ADMIN.value


def scope_to_book(stmt: Select, user: Any, column=Investor.advisor_id) -> Select:
    """Advisors see their own book; admins read across the firm."""
    if is_admin(user):
        return stmt
    return stmt.where(column == user.id)


async def get(db: AsyncSession, investor_id: UUID) -> Investor | None:
    stmt = (
        select(Investor)
        .options(
            selectinload(Investor.model_portfolio),
            selectinload(Investor.portfolios),
        )
        .where(Investor.id == investor_id)
    )
    return (await db.execute(stmt)).scalars().first()


async def get_scoped(db: AsyncSession, investor_id: UUID, user: Any) -> Investor:
    investor = await get(db, investor_id)
    if investor is None or (not is_admin(user) and investor.advisor_id != user.id):
        raise NotFoundError(f"Investor {investor_id} not found")
    return investor


async def get_by_client_code(db: AsyncSession, client_code: str) -> Investor | None:
    result = await db.execute(select(Investor).where(Investor.client_code == client_code))
    return result.scalar_one_or_none()


async def list_for_user(
    db: AsyncSession,
    user: Any,
    *,
    search: str | None = None,
    risk_category: str | None = None,
    segment: str | None = None,
    is_active: bool | None = True,
    advisor_id: UUID | None = None,
    offset: int = 0,
    limit: int = 50,
) -> tuple[list[Investor], int]:
    stmt = select(Investor).options(selectinload(Investor.model_portfolio))
    stmt = scope_to_book(stmt, user)
    if advisor_id is not None and is_admin(user):
        stmt = stmt.where(Investor.advisor_id == advisor_id)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            func.lower(Investor.full_name).like(pattern.lower())
            | func.lower(Investor.client_code).like(pattern.lower())
        )
    if risk_category:
        stmt = stmt.where(Investor.risk_category == risk_category)
    if segment:
        stmt = stmt.where(Investor.segment == segment)
    if is_active is not None:
        stmt = stmt.where(Investor.is_active.is_(is_active))

    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total = (await db.execute(count_stmt)).scalar_one()

    stmt = stmt.order_by(Investor.full_name.asc()).offset(offset).limit(limit)
    rows = list((await db.execute(stmt)).scalars().unique().all())
    return rows, int(total)


async def ids_for_user(db: AsyncSession, user: Any) -> list[UUID]:
    stmt = scope_to_book(select(Investor.id).where(Investor.is_active.is_(True)), user)
    return [row for row in (await db.execute(stmt)).scalars().all()]


async def create(db: AsyncSession, payload: dict[str, Any]) -> Investor:
    existing = await get_by_client_code(db, payload["client_code"])
    if existing is not None:
        raise ConflictError(
            f"Client code {payload['client_code']} is already in use",
            details={"client_code": payload["client_code"]},
        )
    investor = Investor(**payload)
    db.add(investor)
    await db.flush()
    await db.refresh(investor)
    return investor


async def update(db: AsyncSession, investor: Investor, changes: dict[str, Any]) -> Investor:
    for key, value in changes.items():
        setattr(investor, key, value)
    await db.flush()
    await db.refresh(investor)
    return investor


async def model_portfolio_for(db: AsyncSession, investor: Investor) -> ModelPortfolio | None:
    """The investor's explicit model, else the active model for their risk category."""
    if investor.model_portfolio_id:
        stmt = (
            select(ModelPortfolio)
            .options(selectinload(ModelPortfolio.allocations))
            .where(ModelPortfolio.id == investor.model_portfolio_id)
        )
        found = (await db.execute(stmt)).scalar_one_or_none()
        if found is not None:
            return found
    stmt = (
        select(ModelPortfolio)
        .options(selectinload(ModelPortfolio.allocations))
        .where(
            ModelPortfolio.risk_category == investor.risk_category,
            ModelPortfolio.is_active.is_(True),
        )
        .order_by(ModelPortfolio.version.desc(), ModelPortfolio.created_at.desc())
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


# ---------------------------------------------------------------------------
# Dashboard roll-ups
# ---------------------------------------------------------------------------
async def latest_runs_by_investor(
    db: AsyncSession, investor_ids: Sequence[UUID]
) -> dict[UUID, AnalysisRun]:
    """Most recent successful run per investor, keyed by investor id."""
    if not investor_ids:
        return {}
    stmt = (
        select(Portfolio.investor_id, AnalysisRun)
        .join(Portfolio, Portfolio.id == AnalysisRun.portfolio_id)
        .where(
            Portfolio.investor_id.in_(list(investor_ids)),
            AnalysisRun.status == RunStatus.SUCCESS,
        )
        .order_by(Portfolio.investor_id, AnalysisRun.created_at.desc())
    )
    out: dict[UUID, AnalysisRun] = {}
    for investor_id, run in (await db.execute(stmt)).all():
        out.setdefault(investor_id, run)
    return out


async def open_insight_counts(
    db: AsyncSession, investor_ids: Sequence[UUID]
) -> dict[UUID, int]:
    if not investor_ids:
        return {}
    stmt = (
        select(Insight.investor_id, func.count(Insight.id))
        .where(
            Insight.investor_id.in_(list(investor_ids)),
            Insight.status == InsightStatus.OPEN,
        )
        .group_by(Insight.investor_id)
    )
    return {row[0]: int(row[1]) for row in (await db.execute(stmt)).all()}


async def portfolio_values(
    db: AsyncSession, investor_ids: Sequence[UUID]
) -> dict[UUID, Decimal]:
    """Sum of the latest snapshot value across each investor's portfolios."""
    if not investor_ids:
        return {}
    stmt = (
        select(
            Portfolio.investor_id,
            func.coalesce(func.sum(PortfolioSnapshot.total_current_value), 0),
        )
        .join(PortfolioSnapshot, PortfolioSnapshot.portfolio_id == Portfolio.id)
        .where(
            Portfolio.investor_id.in_(list(investor_ids)),
            PortfolioSnapshot.is_latest.is_(True),
        )
        .group_by(Portfolio.investor_id)
    )
    return {row[0]: Decimal(str(row[1])) for row in (await db.execute(stmt)).all()}


async def advisor_names(db: AsyncSession, advisor_ids: Sequence[UUID]) -> dict[UUID, str]:
    if not advisor_ids:
        return {}
    stmt = select(User.id, User.full_name).where(User.id.in_(list(advisor_ids)))
    return {row[0]: row[1] for row in (await db.execute(stmt)).all()}
