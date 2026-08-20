"""Insight queries: filters, the action queue, and carry-forward lookups."""
from __future__ import annotations

from typing import Any, Sequence
from uuid import UUID

from sqlalchemy import String, case, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.constants import SEVERITY_RANK, InsightStatus, Severity
from app.core.exceptions import NotFoundError
from app.models.insight import Insight, InsightAction, InsightHolding
from app.models.investor import Investor
from app.repositories.investor_repo import is_admin

#: Postgres sorts the ``severity`` enum by declaration order, which is not the
#: order the action queue needs, so rank explicitly.
SEVERITY_ORDER = case(
    {
        Severity.CRITICAL.value: 4,
        Severity.HIGH.value: 3,
        Severity.MEDIUM.value: 2,
        Severity.LOW.value: 1,
    },
    value=cast(Insight.severity, String),
    else_=0,
)


def severity_rank(severity: Any) -> int:
    key = severity.value if hasattr(severity, "value") else str(severity)
    try:
        return SEVERITY_RANK[Severity(key)]
    except (ValueError, KeyError):
        return 0


def _scoped(stmt, user: Any):
    if is_admin(user):
        return stmt
    return stmt.join(Investor, Investor.id == Insight.investor_id).where(
        Investor.advisor_id == user.id
    )


async def get_scoped(db: AsyncSession, insight_id: UUID, user: Any) -> Insight:
    stmt = (
        select(Insight)
        .options(
            selectinload(Insight.investor),
            selectinload(Insight.rule_definition),
            selectinload(Insight.rule_config),
            selectinload(Insight.analysis_run),
            selectinload(Insight.actions).selectinload(InsightAction.advisor),
            selectinload(Insight.insight_holdings).selectinload(InsightHolding.holding),
        )
        .where(Insight.id == insight_id)
    )
    insight = (await db.execute(stmt)).scalar_one_or_none()
    if insight is None:
        raise NotFoundError(f"Insight {insight_id} not found")
    if not is_admin(user) and insight.investor.advisor_id != user.id:
        # Ownership violations look identical to a genuine miss (architecture 4.7).
        raise NotFoundError(f"Insight {insight_id} not found")
    return insight


async def search(
    db: AsyncSession,
    user: Any,
    *,
    investor_id: UUID | None = None,
    analysis_run_id: UUID | None = None,
    severity: Sequence[str] | None = None,
    insight_type: str | None = None,
    status: Sequence[str] | None = None,
    rule_code: str | None = None,
    offset: int = 0,
    limit: int = 50,
) -> tuple[list[Insight], int]:
    stmt = select(Insight).options(
        selectinload(Insight.investor), selectinload(Insight.rule_definition)
    )
    stmt = _scoped(stmt, user)
    if investor_id:
        stmt = stmt.where(Insight.investor_id == investor_id)
    if analysis_run_id:
        stmt = stmt.where(Insight.analysis_run_id == analysis_run_id)
    if severity:
        stmt = stmt.where(Insight.severity.in_(list(severity)))
    if insight_type:
        stmt = stmt.where(Insight.insight_type == insight_type)
    if status:
        stmt = stmt.where(Insight.status.in_(list(status)))
    if rule_code:
        from app.models.config import RuleDefinition

        stmt = stmt.join(
            RuleDefinition, RuleDefinition.id == Insight.rule_definition_id
        ).where(RuleDefinition.code == rule_code)

    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total = (await db.execute(count_stmt)).scalar_one()

    stmt = stmt.order_by(
        SEVERITY_ORDER.desc(),
        Insight.priority_score.desc(),
        Insight.affected_amount.desc(),
        Insight.created_at.desc(),
    ).offset(offset).limit(limit)
    rows = list((await db.execute(stmt)).scalars().unique().all())
    return rows, int(total)


async def action_queue(
    db: AsyncSession,
    user: Any,
    *,
    limit: int = 200,
    investor_id: UUID | None = None,
    severity: Sequence[str] | None = None,
) -> list[Insight]:
    """README 6.1 STEP 9 ordering, restricted to open insights."""
    stmt = (
        select(Insight)
        .options(selectinload(Insight.investor), selectinload(Insight.rule_definition))
        .where(Insight.status == InsightStatus.OPEN)
    )
    stmt = _scoped(stmt, user)
    if investor_id:
        stmt = stmt.where(Insight.investor_id == investor_id)
    if severity:
        stmt = stmt.where(Insight.severity.in_(list(severity)))
    stmt = stmt.order_by(
        SEVERITY_ORDER.desc(),
        Insight.priority_score.desc(),
        Insight.affected_amount.desc(),
    ).limit(limit)
    return list((await db.execute(stmt)).scalars().unique().all())


async def for_run(db: AsyncSession, analysis_run_id: UUID) -> list[Insight]:
    stmt = (
        select(Insight)
        .options(
            selectinload(Insight.rule_definition),
            selectinload(Insight.insight_holdings),
        )
        .where(Insight.analysis_run_id == analysis_run_id)
        .order_by(
            SEVERITY_ORDER.desc(),
            Insight.priority_score.desc(),
            Insight.affected_amount.desc(),
        )
    )
    return list((await db.execute(stmt)).scalars().unique().all())


async def by_fingerprint_for_run(
    db: AsyncSession, analysis_run_id: UUID
) -> dict[str, Insight]:
    return {i.insight_fingerprint: i for i in await for_run(db, analysis_run_id)}


async def latest_open_by_fingerprint(
    db: AsyncSession, investor_id: UUID, exclude_run_id: UUID | None = None
) -> dict[str, Insight]:
    """Most recent live insight per fingerprint for an investor.

    Used when there is no immediately preceding run to diff against (e.g. the
    first run after a fresh ingestion) so an advisor's decision still survives.
    """
    stmt = select(Insight).where(
        Insight.investor_id == investor_id,
        Insight.status.notin_([InsightStatus.SUPERSEDED, InsightStatus.RESOLVED]),
    )
    if exclude_run_id:
        stmt = stmt.where(Insight.analysis_run_id != exclude_run_id)
    stmt = stmt.order_by(Insight.created_at.desc())
    out: dict[str, Insight] = {}
    for insight in (await db.execute(stmt)).scalars().unique().all():
        out.setdefault(insight.insight_fingerprint, insight)
    return out


async def counts_by_status(db: AsyncSession, investor_ids: Sequence[UUID]) -> dict[UUID, dict]:
    if not investor_ids:
        return {}
    stmt = (
        select(Insight.investor_id, Insight.status, func.count(Insight.id))
        .where(Insight.investor_id.in_(list(investor_ids)))
        .group_by(Insight.investor_id, Insight.status)
    )
    out: dict[UUID, dict] = {}
    for investor_id, status, count in (await db.execute(stmt)).all():
        key = status.value if hasattr(status, "value") else str(status)
        out.setdefault(investor_id, {})[key] = int(count)
    return out


async def add_action(
    db: AsyncSession,
    *,
    insight_id: UUID,
    advisor_id: UUID,
    action_type: Any,
    note: str | None = None,
    snooze_until: Any = None,
) -> InsightAction:
    action = InsightAction(
        insight_id=insight_id,
        advisor_id=advisor_id,
        action_type=action_type,
        note=note,
        snooze_until=snooze_until,
    )
    db.add(action)
    await db.flush()
    return action
