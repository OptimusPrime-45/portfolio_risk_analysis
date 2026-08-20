"""Analysis-run reads/writes, scoped like everything else to the caller's book."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Sequence
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.constants import RunStatus, TriggerType
from app.core.exceptions import NotFoundError
from app.models.analysis import AnalysisRun
from app.models.insight import Insight
from app.models.portfolio import Portfolio
from app.repositories.investor_repo import is_admin


async def create_run(
    db: AsyncSession,
    *,
    portfolio_id: UUID,
    snapshot_id: UUID,
    triggered_by: UUID,
    trigger_type: TriggerType,
    config_fingerprint: str,
    batch_run_id: UUID | None = None,
) -> AnalysisRun:
    run = AnalysisRun(
        portfolio_id=portfolio_id,
        snapshot_id=snapshot_id,
        batch_run_id=batch_run_id,
        triggered_by=triggered_by,
        trigger_type=trigger_type,
        config_fingerprint=config_fingerprint,
        status=RunStatus.RUNNING,
        started_at=datetime.now(timezone.utc),
    )
    db.add(run)
    await db.flush()
    return run


async def create_queued_run(
    db: AsyncSession,
    *,
    portfolio_id: UUID,
    snapshot_id: UUID,
    triggered_by: UUID,
    trigger_type: TriggerType,
    batch_run_id: UUID | None = None,
) -> AnalysisRun:
    """A placeholder row so a 202 can return a pollable run id.

    ``config_fingerprint`` is NOT NULL and is not known until the resolver has
    run, so it starts empty and is stamped when the worker picks the run up.
    """
    run = AnalysisRun(
        portfolio_id=portfolio_id,
        snapshot_id=snapshot_id,
        batch_run_id=batch_run_id,
        triggered_by=triggered_by,
        trigger_type=trigger_type,
        config_fingerprint="",
        status=RunStatus.QUEUED,
    )
    db.add(run)
    await db.flush()
    return run


async def get(db: AsyncSession, run_id: UUID) -> AnalysisRun | None:
    return await db.get(AnalysisRun, run_id)


async def get_scoped(db: AsyncSession, run_id: UUID, user: Any) -> AnalysisRun:
    stmt = (
        select(AnalysisRun)
        .options(selectinload(AnalysisRun.portfolio).selectinload(Portfolio.investor))
        .where(AnalysisRun.id == run_id)
    )
    run = (await db.execute(stmt)).scalar_one_or_none()
    if run is None:
        raise NotFoundError(f"Analysis run {run_id} not found")
    if not is_admin(user) and run.portfolio.investor.advisor_id != user.id:
        raise NotFoundError(f"Analysis run {run_id} not found")
    return run


async def latest_for_portfolio(
    db: AsyncSession, portfolio_id: UUID, *, status: RunStatus | None = RunStatus.SUCCESS
) -> AnalysisRun | None:
    stmt = select(AnalysisRun).where(AnalysisRun.portfolio_id == portfolio_id)
    if status is not None:
        stmt = stmt.where(AnalysisRun.status == status)
    stmt = stmt.order_by(AnalysisRun.created_at.desc()).limit(1)
    return (await db.execute(stmt)).scalar_one_or_none()


async def previous_successful_run(
    db: AsyncSession, portfolio_id: UUID, *, before_run_id: UUID
) -> AnalysisRun | None:
    """The run whose insight state a new run must carry forward from."""
    current = await db.get(AnalysisRun, before_run_id)
    if current is None:
        return None
    stmt = (
        select(AnalysisRun)
        .where(
            AnalysisRun.portfolio_id == portfolio_id,
            AnalysisRun.id != before_run_id,
            AnalysisRun.status == RunStatus.SUCCESS,
            AnalysisRun.created_at <= current.created_at,
        )
        .order_by(AnalysisRun.created_at.desc())
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def list_runs(
    db: AsyncSession,
    user: Any,
    *,
    portfolio_id: UUID | None = None,
    investor_id: UUID | None = None,
    batch_run_id: UUID | None = None,
    limit: int = 50,
) -> list[AnalysisRun]:
    stmt = (
        select(AnalysisRun)
        .join(Portfolio, Portfolio.id == AnalysisRun.portfolio_id)
        .options(selectinload(AnalysisRun.portfolio))
    )
    if not is_admin(user):
        from app.models.investor import Investor

        stmt = stmt.join(Investor, Investor.id == Portfolio.investor_id).where(
            Investor.advisor_id == user.id
        )
    if portfolio_id:
        stmt = stmt.where(AnalysisRun.portfolio_id == portfolio_id)
    if investor_id:
        stmt = stmt.where(Portfolio.investor_id == investor_id)
    if batch_run_id:
        stmt = stmt.where(AnalysisRun.batch_run_id == batch_run_id)
    stmt = stmt.order_by(AnalysisRun.created_at.desc()).limit(limit)
    return list((await db.execute(stmt)).scalars().unique().all())


async def severity_mix(db: AsyncSession, run_ids: Sequence[UUID]) -> dict[UUID, dict[str, int]]:
    if not run_ids:
        return {}
    stmt = (
        select(Insight.analysis_run_id, Insight.severity, func.count(Insight.id))
        .where(Insight.analysis_run_id.in_(list(run_ids)))
        .group_by(Insight.analysis_run_id, Insight.severity)
    )
    out: dict[UUID, dict[str, int]] = {}
    for run_id, severity, count in (await db.execute(stmt)).all():
        key = severity.value if hasattr(severity, "value") else str(severity)
        out.setdefault(run_id, {})[key] = int(count)
    return out


async def runs_for_batch(db: AsyncSession, batch_run_id: UUID) -> list[AnalysisRun]:
    stmt = (
        select(AnalysisRun)
        .options(selectinload(AnalysisRun.portfolio).selectinload(Portfolio.investor))
        .where(AnalysisRun.batch_run_id == batch_run_id)
        .order_by(AnalysisRun.created_at.asc())
    )
    return list((await db.execute(stmt)).scalars().unique().all())
