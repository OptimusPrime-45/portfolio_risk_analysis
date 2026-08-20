"""Book / firm-wide batch analysis and its roll-up (README 6.3).

Fan-out is sequential on purpose: every run shares one Neon connection pool and
the demo book is tens of clients, not thousands. ``completed_count`` /
``failed_count`` are committed as each client finishes so the UI can poll a
progress bar rather than stare at a spinner.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import (
    BatchScope,
    BatchStatus,
    InsightStatus,
    Role,
    RuleCode,
    RunStatus,
    TriggerType,
)
from app.core.exceptions import NotFoundError, PermissionDeniedError
from app.core.logging import get_logger
from app.db.session import AsyncSessionLocal
from app.models.batch import BatchRun
from app.models.config import RuleDefinition
from app.models.insight import Insight
from app.models.investor import Investor
from app.repositories import analysis_repo, investor_repo
from app.services import analysis_service, audit_service

logger = get_logger(__name__)

ALLOCATION_RULES = {
    RuleCode.ASSET_ALLOCATION_MISMATCH.value,
    RuleCode.RISK_PROFILE_MISMATCH.value,
}


def _is_admin(user: Any) -> bool:
    return investor_repo.is_admin(user)


async def _target_investors(
    db: AsyncSession, user: Any, scope: BatchScope, scope_ref_key: str | None
) -> list[Investor]:
    stmt = select(Investor).where(Investor.is_active.is_(True))
    if scope is BatchScope.FIRM:
        if not _is_admin(user):
            raise PermissionDeniedError(
                "Firm-wide batch analysis is an admin capability; "
                "advisors run 'my_book'",
                details={"required": [Role.ADMIN.value]},
            )
    elif scope is BatchScope.SEGMENT:
        if not scope_ref_key:
            raise NotFoundError("scope_ref_key is required for a segment batch")
        stmt = stmt.where(Investor.segment == scope_ref_key)
        if not _is_admin(user):
            stmt = stmt.where(Investor.advisor_id == user.id)
    else:  # MY_BOOK
        advisor_id = user.id
        if _is_admin(user) and scope_ref_key:
            try:
                advisor_id = UUID(scope_ref_key)
            except ValueError as exc:
                raise NotFoundError("scope_ref_key must be an advisor id") from exc
        stmt = stmt.where(Investor.advisor_id == advisor_id)

    stmt = stmt.order_by(Investor.full_name.asc())
    return list((await db.execute(stmt)).scalars().all())


async def create_batch(
    db: AsyncSession,
    user: Any,
    *,
    scope: BatchScope,
    scope_ref_key: str | None = None,
    ip: str | None = None,
) -> BatchRun:
    investors = await _target_investors(db, user, scope, scope_ref_key)
    batch = BatchRun(
        initiated_by=user.id,
        scope=scope,
        scope_ref_key=scope_ref_key,
        investor_count=len(investors),
        completed_count=0,
        failed_count=0,
        status=BatchStatus.QUEUED,
        summary_json={"investor_ids": [str(i.id) for i in investors]},
    )
    db.add(batch)
    await db.flush()
    await audit_service.log(
        db,
        actor_user_id=user.id,
        action="BATCH_ANALYSIS_TRIGGERED",
        entity_type="batch_run",
        entity_id=batch.id,
        after={"scope": scope, "scope_ref_key": scope_ref_key, "investor_count": len(investors)},
        ip=ip,
    )
    await db.commit()
    return batch


async def execute_batch(batch_id: UUID, triggered_by: UUID) -> None:
    """Background worker body. Owns its own session; never reuses the request's."""
    async with AsyncSessionLocal() as db:
        batch = await db.get(BatchRun, batch_id)
        if batch is None:
            logger.error("Batch %s vanished before it could run", batch_id)
            return
        investor_ids = [
            UUID(x) for x in (batch.summary_json or {}).get("investor_ids", [])
        ]
        batch.status = BatchStatus.RUNNING
        batch.started_at = datetime.now(timezone.utc)
        await db.commit()

        run_ids: list[UUID] = []
        for investor_id in investor_ids:
            try:
                run = await analysis_service.run_for_investor(
                    db,
                    investor_id,
                    triggered_by,
                    trigger_type=TriggerType.BATCH,
                    batch_run_id=batch_id,
                )
            except Exception as exc:  # one bad client must not stop the book
                logger.exception("Batch %s: investor %s failed", batch_id, investor_id)
                await db.rollback()
                run = None
                batch = await db.get(BatchRun, batch_id)
                batch.failed_count += 1
                await db.commit()
                continue

            batch = await db.get(BatchRun, batch_id)
            if run is None:
                # No snapshot to analyse: not a failure, just nothing to do.
                batch.completed_count += 1
            elif run.status == RunStatus.SUCCESS:
                run_ids.append(run.id)
                batch.completed_count += 1
            else:
                batch.failed_count += 1
            await db.commit()

        batch = await db.get(BatchRun, batch_id)
        summary = await build_rollup(db, batch_id)
        batch.summary_json = {
            **(batch.summary_json or {}),
            **audit_service.jsonable(summary),
        }
        if batch.failed_count and batch.completed_count:
            batch.status = BatchStatus.PARTIAL
        elif batch.failed_count and not batch.completed_count:
            batch.status = BatchStatus.FAILED
        else:
            batch.status = BatchStatus.SUCCESS
        batch.completed_at = datetime.now(timezone.utc)
        await db.commit()
        logger.info(
            "Batch %s finished: %d ok, %d failed", batch_id, batch.completed_count,
            batch.failed_count,
        )


async def build_rollup(db: AsyncSession, batch_id: UUID) -> dict[str, Any]:
    """Aggregate the numbers the 'advisor-wide opportunity' screen reads."""
    runs = await analysis_repo.runs_for_batch(db, batch_id)
    ok_runs = [r for r in runs if r.status == RunStatus.SUCCESS]
    run_ids = [r.id for r in ok_runs]

    insights: list[Insight] = []
    if run_ids:
        stmt = select(Insight).where(Insight.analysis_run_id.in_(run_ids))
        insights = list((await db.execute(stmt)).scalars().unique().all())

    definitions = {
        d.id: d.code for d in (await db.execute(select(RuleDefinition))).scalars().all()
    }

    severity_mix: dict[str, int] = defaultdict(int)
    per_rule: dict[str, dict[str, Any]] = {}
    idle_cash_total = Decimal("0")
    clients_with_idle_cash: set[UUID] = set()
    clients_breaching_allocation: set[UUID] = set()

    for insight in insights:
        code = definitions.get(insight.rule_definition_id, "UNKNOWN")
        severity = (
            insight.severity.value if hasattr(insight.severity, "value") else str(insight.severity)
        )
        severity_mix[severity] += 1
        bucket = per_rule.setdefault(
            code,
            {"rule_code": code, "insights_count": 0, "investors": set(), "amount": Decimal("0")},
        )
        bucket["insights_count"] += 1
        bucket["investors"].add(insight.investor_id)
        bucket["amount"] += Decimal(str(insight.affected_amount or 0))

        if code == RuleCode.IDLE_CASH.value:
            idle_cash_total += Decimal(str(insight.observed_amount or insight.affected_amount or 0))
            clients_with_idle_cash.add(insight.investor_id)
        if code in ALLOCATION_RULES:
            clients_breaching_allocation.add(insight.investor_id)

    total_at_risk = sum(
        (Decimal(str(r.total_amount_at_risk or 0)) for r in ok_runs), Decimal("0")
    )
    total_opportunity = sum(
        (Decimal(str(r.total_opportunity_amount or 0)) for r in ok_runs), Decimal("0")
    )
    healths = [Decimal(str(r.health_score)) for r in ok_runs if r.health_score is not None]
    average_health = (
        (sum(healths, Decimal("0")) / Decimal(len(healths))).quantize(Decimal("0.01"))
        if healths
        else None
    )

    top_rules = sorted(
        (
            {
                "rule_code": v["rule_code"],
                "insights_count": v["insights_count"],
                "investors_count": len(v["investors"]),
                "total_affected_amount": v["amount"],
            }
            for v in per_rule.values()
        ),
        key=lambda r: (-r["insights_count"], -r["total_affected_amount"], r["rule_code"]),
    )

    from app.utils.money import format_compact_rupees

    headline = (
        f"{format_compact_rupees(idle_cash_total)} idle cash across "
        f"{len(clients_with_idle_cash)} client(s)"
        if clients_with_idle_cash
        else f"{len(ok_runs)} client(s) analysed, {len(insights)} insight(s) raised"
    )

    return {
        "total_amount_at_risk": total_at_risk,
        "total_opportunity_amount": total_opportunity,
        "total_idle_cash": idle_cash_total,
        "clients_with_idle_cash": len(clients_with_idle_cash),
        "clients_breaching_allocation": len(clients_breaching_allocation),
        "clients_analysed": len(ok_runs),
        "clients_failed": len([r for r in runs if r.status != RunStatus.SUCCESS]),
        "insights_count": len(insights),
        "severity_mix": dict(severity_mix),
        "average_health_score": average_health,
        "top_rules": top_rules[:10],
        "headline": headline,
    }


async def client_rows(db: AsyncSession, batch_id: UUID) -> list[dict[str, Any]]:
    runs = await analysis_repo.runs_for_batch(db, batch_id)
    rows = []
    for run in runs:
        investor = run.portfolio.investor
        rows.append(
            {
                "investor_id": investor.id,
                "investor_name": investor.full_name,
                "client_code": investor.client_code,
                "run_id": run.id,
                "status": run.status.value if hasattr(run.status, "value") else str(run.status),
                "health_score": run.health_score,
                "insights_count": run.insights_count,
                "total_amount_at_risk": run.total_amount_at_risk,
                "total_opportunity_amount": run.total_opportunity_amount,
                "error_message": run.error_message,
            }
        )
    rows.sort(key=lambda r: (r["health_score"] is None, r["health_score"] or 0))
    return rows


async def get_scoped(db: AsyncSession, batch_id: UUID, user: Any) -> BatchRun:
    batch = await db.get(BatchRun, batch_id)
    if batch is None:
        raise NotFoundError(f"Batch run {batch_id} not found")
    if not _is_admin(user) and batch.initiated_by != user.id:
        raise NotFoundError(f"Batch run {batch_id} not found")
    return batch


async def open_insight_ids(db: AsyncSession, investor_ids: Sequence[UUID]) -> list[UUID]:
    if not investor_ids:
        return []
    stmt = select(Insight.id).where(
        Insight.investor_id.in_(list(investor_ids)),
        Insight.status == InsightStatus.OPEN,
    )
    return list((await db.execute(stmt)).scalars().all())
