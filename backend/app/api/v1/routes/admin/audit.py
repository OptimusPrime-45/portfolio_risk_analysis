"""``/admin/audit-logs`` and ``/admin/overview`` - the governance trail and the
firm-wide analytics tile the admin console opens on.

``audit_logs`` is append-only by design: there is deliberately no POST, PATCH or
DELETE here. Rows are written by the services that perform the change, never by
a caller, so the trail cannot be edited to disagree with what happened.

``/admin/overview`` lives in this module because it is the read-only governance
view of the same data - insight distribution, top firing rules, rupees at risk -
and because every admin router in this package is mounted under ``/admin``.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import distinct, func, select
from sqlalchemy.orm import selectinload

from app.core.constants import (
    DISCLAIMER,
    InsightStatus,
    RiskCategory,
    Role,
    Severity,
)
from app.core.dependencies import DbSession, require_admin
from app.models.analysis import AnalysisRun
from app.models.audit import AuditLog
from app.models.config import RuleConfig, RuleDefinition
from app.models.insight import Insight
from app.models.investor import Investor
from app.models.portfolio import Portfolio, PortfolioSnapshot
from app.models.user import User
from app.schemas.admin import (
    AdminOverview,
    AdvisorLoad,
    AuditLogOut,
    AuditLogPage,
    SeverityCount,
    TopRule,
)
from app.services import config_service as svc

router = APIRouter()

ZERO = Decimal("0")

#: Statuses that still demand advisor attention - what "open" means on a tile.
LIVE_STATUSES = (InsightStatus.OPEN, InsightStatus.ACKNOWLEDGED, InsightStatus.SNOOZED)


@router.get("/audit-logs", response_model=AuditLogPage, tags=["admin:audit"])
async def list_audit_logs(
    db: DbSession,
    _admin=Depends(require_admin),
    action: Optional[str] = Query(default=None, description="Exact audit verb."),
    entity_type: Optional[str] = Query(default=None),
    entity_id: Optional[UUID] = Query(default=None),
    actor_user_id: Optional[UUID] = Query(default=None),
    since: Optional[datetime] = Query(default=None),
    until: Optional[datetime] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> AuditLogPage:
    """Filterable governance trail, newest first.

    Every filter narrows the same query, so "what did this admin change to this
    rule last week" is one request. The distinct verbs and entity types are
    returned alongside the page to populate the console's filter dropdowns
    without a second round trip.
    """
    filters = []
    if action:
        filters.append(AuditLog.action == action)
    if entity_type:
        filters.append(AuditLog.entity_type == entity_type)
    if entity_id:
        filters.append(AuditLog.entity_id == entity_id)
    if actor_user_id:
        filters.append(AuditLog.actor_user_id == actor_user_id)
    if since:
        filters.append(AuditLog.created_at >= since)
    if until:
        filters.append(AuditLog.created_at <= until)

    total = (
        await db.execute(select(func.count(AuditLog.id)).where(*filters))
    ).scalar_one()

    stmt = (
        select(AuditLog, User.email, User.full_name)
        .join(User, User.id == AuditLog.actor_user_id)
        .where(*filters)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(limit)
        .offset(offset)
    )
    items = [
        AuditLogOut(
            id=log.id,
            actor_user_id=log.actor_user_id,
            actor_email=email,
            actor_name=name,
            action=log.action,
            entity_type=log.entity_type,
            entity_id=log.entity_id,
            before_json=log.before_json,
            after_json=log.after_json,
            ip_address=log.ip_address,
            created_at=log.created_at,
        )
        for log, email, name in (await db.execute(stmt)).all()
    ]

    actions = [
        row[0]
        for row in (
            await db.execute(select(distinct(AuditLog.action)).order_by(AuditLog.action))
        ).all()
    ]
    entity_types = [
        row[0]
        for row in (
            await db.execute(
                select(distinct(AuditLog.entity_type)).order_by(AuditLog.entity_type)
            )
        ).all()
    ]

    return AuditLogPage(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        actions=actions,
        entity_types=entity_types,
    )


@router.get("/overview", response_model=AdminOverview, tags=["admin:overview"])
async def admin_overview(db: DbSession, _admin=Depends(require_admin)) -> AdminOverview:
    """Firm-wide analytics: insight distribution, top rules, rupees at risk.

    Rupee totals come from the **latest** ``analysis_run`` per portfolio, not from
    summing every insight ever raised: an insight can be named by two rules at
    once and run-level totals already de-duplicate by holding
    (architecture 4.4), so summing insights would inflate the first number an
    admin reads.
    """
    role_counts = {
        svc._enum_value(role): count
        for role, count in (
            await db.execute(select(User.role, func.count(User.id)).group_by(User.role))
        ).all()
    }

    investors = (
        await db.execute(
            select(func.count(Investor.id)).where(Investor.is_active.is_(True))
        )
    ).scalar_one()
    portfolios = (await db.execute(select(func.count(Portfolio.id)))).scalar_one()

    total_aum = (
        await db.execute(
            select(func.coalesce(func.sum(PortfolioSnapshot.total_current_value), 0)).where(
                PortfolioSnapshot.is_latest.is_(True)
            )
        )
    ).scalar_one()

    # Latest run per portfolio, so re-runs do not double count.
    latest_run_ids = (
        select(func.max(AnalysisRun.created_at).label("created_at"), AnalysisRun.portfolio_id)
        .group_by(AnalysisRun.portfolio_id)
        .subquery()
    )
    latest_runs = list(
        (
            await db.execute(
                select(AnalysisRun).join(
                    latest_run_ids,
                    (AnalysisRun.portfolio_id == latest_run_ids.c.portfolio_id)
                    & (AnalysisRun.created_at == latest_run_ids.c.created_at),
                )
            )
        )
        .scalars()
        .all()
    )
    amount_at_risk = sum((svc._dec(r.total_amount_at_risk) for r in latest_runs), ZERO)
    opportunity = sum((svc._dec(r.total_opportunity_amount) for r in latest_runs), ZERO)
    health_scores = [svc._dec(r.health_score) for r in latest_runs if r.health_score is not None]
    average_health = (
        (sum(health_scores, ZERO) / Decimal(len(health_scores))).quantize(Decimal("0.01"))
        if health_scores
        else None
    )

    severity_rows = (
        await db.execute(
            select(
                Insight.severity,
                func.count(Insight.id),
                func.coalesce(func.sum(Insight.affected_amount), 0),
            )
            .where(Insight.status.in_(LIVE_STATUSES))
            .group_by(Insight.severity)
        )
    ).all()
    by_severity = {svc._enum_value(sev): (count, amt) for sev, count, amt in severity_rows}
    distribution = [
        SeverityCount(
            severity=sev.value,
            count=by_severity.get(sev.value, (0, ZERO))[0],
            amount=svc._dec(by_severity.get(sev.value, (0, ZERO))[1]),
        )
        for sev in (Severity.CRITICAL, Severity.HIGH, Severity.MEDIUM, Severity.LOW)
    ]

    rule_rows = (
        await db.execute(
            select(
                RuleDefinition.code,
                RuleDefinition.name,
                RuleDefinition.insight_type,
                func.count(Insight.id),
                func.count(Insight.id).filter(Insight.status.in_(LIVE_STATUSES)),
                func.coalesce(func.sum(Insight.affected_amount), 0),
            )
            .join(Insight, Insight.rule_definition_id == RuleDefinition.id)
            .group_by(RuleDefinition.code, RuleDefinition.name, RuleDefinition.insight_type)
            .order_by(func.count(Insight.id).desc())
            .limit(10)
        )
    ).all()
    top_rules = [
        TopRule(
            rule_code=code,
            rule_name=name,
            insight_type=svc._enum_value(insight_type),
            count=count,
            open_count=open_count,
            amount=svc._dec(amount),
        )
        for code, name, insight_type, count, open_count, amount in rule_rows
    ]

    by_risk = {
        svc._enum_value(rc): count
        for rc, count in (
            await db.execute(
                select(Investor.risk_category, func.count(Investor.id))
                .where(Investor.is_active.is_(True))
                .group_by(Investor.risk_category)
            )
        ).all()
    }
    investors_by_risk = {rc.value: by_risk.get(rc.value, 0) for rc in RiskCategory}

    advisor_rows = list(
        (
            await db.execute(
                select(User)
                .options(selectinload(User.advisor_profile))
                .where(User.role == Role.ADVISOR)
                .order_by(User.full_name)
            )
        )
        .scalars()
        .all()
    )
    book_sizes = {
        row[0]: row[1]
        for row in (
            await db.execute(
                select(Investor.advisor_id, func.count(Investor.id))
                .where(Investor.is_active.is_(True))
                .group_by(Investor.advisor_id)
            )
        ).all()
    }
    open_by_advisor = {
        row[0]: row[1]
        for row in (
            await db.execute(
                select(Investor.advisor_id, func.count(Insight.id))
                .join(Insight, Insight.investor_id == Investor.id)
                .where(Insight.status.in_(LIVE_STATUSES))
                .group_by(Investor.advisor_id)
            )
        ).all()
    }
    advisor_load = [
        AdvisorLoad(
            advisor_id=a.id,
            full_name=a.full_name,
            email=a.email,
            investor_count=book_sizes.get(a.id, 0),
            open_insight_count=open_by_advisor.get(a.id, 0),
            can_override_thresholds=bool(
                a.advisor_profile and a.advisor_profile.can_override_thresholds
            ),
        )
        for a in advisor_rows
    ]

    active_configs = (
        await db.execute(
            select(func.count(RuleConfig.id)).where(RuleConfig.superseded_by_id.is_(None))
        )
    ).scalar_one()
    config_versions = (await db.execute(select(func.count(RuleConfig.id)))).scalar_one()
    audit_events = (await db.execute(select(func.count(AuditLog.id)))).scalar_one()

    open_insights = sum(band.count for band in distribution)
    total_insights = (await db.execute(select(func.count(Insight.id)))).scalar_one()

    return AdminOverview(
        advisors=role_counts.get(Role.ADVISOR.value, 0),
        admins=role_counts.get(Role.ADMIN.value, 0),
        investors=investors,
        portfolios=portfolios,
        analysed_portfolios=len(latest_runs),
        total_aum=svc._dec(total_aum),
        open_insights=open_insights,
        total_insights=total_insights,
        total_amount_at_risk=amount_at_risk,
        total_opportunity_amount=opportunity,
        average_health_score=average_health,
        insight_distribution=distribution,
        top_rules=top_rules,
        investors_by_risk_category=investors_by_risk,
        advisor_load=advisor_load,
        active_rule_configs=active_configs,
        config_versions=config_versions,
        audit_events=audit_events,
        disclaimer=DISCLAIMER,
    )
