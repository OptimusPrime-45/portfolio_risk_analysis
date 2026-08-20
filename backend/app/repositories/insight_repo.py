import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple
from sqlalchemy import and_, case, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.audit import AuditLog
from app.models.insight import Insight, InsightAction, InsightHolding
from app.models.investor import Investor
from app.models.portfolio import Holding, Portfolio
from app.models.user import User


class InsightRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_insights(
        self,
        user: User,
        investor_id: Optional[uuid.UUID] = None,
        portfolio_id: Optional[uuid.UUID] = None,
        analysis_run_id: Optional[uuid.UUID] = None,
        severity: Optional[str] = None,
        insight_type: Optional[str] = None,
        status: Optional[str] = None,
        dimension: Optional[str] = None,
        limit: int = 50,
        skip: int = 0,
    ) -> Sequence[Insight]:
        """
        Query insights with filters. Scoped to the current advisor's clients
        unless the user is an admin.
        """
        stmt = (
            select(Insight)
            .join(Investor, Insight.investor_id == Investor.id)
            .options(
                selectinload(Insight.holdings).selectinload(InsightHolding.holding).selectinload(Holding.instrument),
                selectinload(Insight.actions),
            )
        )

        filters = []

        # Role-based scoping
        if user.role != "admin":
            filters.append(Investor.advisor_id == user.id)

        if investor_id:
            filters.append(Insight.investor_id == investor_id)

        if analysis_run_id:
            filters.append(Insight.analysis_run_id == analysis_run_id)

        if portfolio_id:
            from app.models.analysis import AnalysisRun
            stmt = stmt.join(AnalysisRun, Insight.analysis_run_id == AnalysisRun.id)
            filters.append(AnalysisRun.portfolio_id == portfolio_id)

        if severity:
            filters.append(Insight.severity == severity.lower())

        if insight_type:
            filters.append(Insight.insight_type == insight_type.lower())

        if status:
            filters.append(Insight.status == status.lower())

        if dimension:
            filters.append(Insight.dimension == dimension.lower())

        if filters:
            stmt = stmt.where(and_(*filters))

        # Severity rank ordering
        severity_rank = case(
            (Insight.severity == "critical", 1),
            (Insight.severity == "high", 2),
            (Insight.severity == "medium", 3),
            (Insight.severity == "low", 4),
            else_=5,
        )

        stmt = stmt.order_by(
            severity_rank.asc(),
            Insight.priority_score.desc(),
            Insight.affected_amount.desc(),
        ).offset(skip).limit(limit)

        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_insight_by_id(self, insight_id: uuid.UUID) -> Optional[Insight]:
        """
        Fetch single insight with contributing holdings, instrument details,
        action history, and investor profile.
        """
        stmt = (
            select(Insight)
            .options(
                selectinload(Insight.holdings).selectinload(InsightHolding.holding).selectinload(Holding.instrument),
                selectinload(Insight.actions),
                selectinload(Insight.analysis_run),
            )
            .where(Insight.id == insight_id)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def user_can_access_insight(self, insight: Insight, user: User) -> bool:
        """
        Check if user has permission to view/act on this insight.
        """
        if user.role == "admin":
            return True
        # Fetch investor's advisor_id
        stmt = select(Investor.advisor_id).where(Investor.id == insight.investor_id)
        result = await self.session.execute(stmt)
        advisor_id = result.scalar_one_or_none()
        return advisor_id == user.id

    async def apply_action(
        self,
        insight: Insight,
        user: User,
        action_type: str,
        note: Optional[str] = None,
        snooze_until: Optional[datetime] = None,
    ) -> InsightAction:
        """
        Applies advisor workflow action to an insight (acknowledge, snooze, dismiss, etc.),
        updates insight status, logs an audit record, and persists the action trail.
        """
        before_state = {
            "status": insight.status,
            "snoozed_until": insight.snoozed_until.isoformat() if insight.snoozed_until else None,
        }

        # Normalize action and map to status
        action_norm = action_type.lower()
        if action_norm == "snooze":
            insight.status = "snoozed"
            insight.snoozed_until = snooze_until
        elif action_norm == "dismiss":
            insight.status = "dismissed"
            insight.snoozed_until = None
        elif action_norm in ("acknowledge", "mark_discussed"):
            insight.status = "acknowledged"
            insight.snoozed_until = None
        elif action_norm == "reopen":
            insight.status = "open"
            insight.snoozed_until = None
        else:
            insight.status = action_norm

        after_state = {
            "status": insight.status,
            "snoozed_until": insight.snoozed_until.isoformat() if insight.snoozed_until else None,
            "action": action_norm,
            "note": note,
        }

        action_record = InsightAction(
            id=uuid.uuid4(),
            insight_id=insight.id,
            advisor_id=user.id,
            action_type=action_norm,
            note=note,
            snooze_until=snooze_until,
            created_at=datetime.now(timezone.utc),
        )
        self.session.add(action_record)

        audit_log = AuditLog(
            id=uuid.uuid4(),
            actor_user_id=user.id,
            action="INSIGHT_ACTION_APPLIED",
            entity_type="insight",
            entity_id=insight.id,
            before_json=before_state,
            after_json=after_state,
            created_at=datetime.now(timezone.utc),
        )
        self.session.add(audit_log)

        await self.session.commit()
        await self.session.refresh(insight)
        return action_record

    async def get_action_queue(
        self,
        advisor_id: uuid.UUID,
        severity: Optional[str] = None,
        insight_type: Optional[str] = None,
        limit: int = 50,
        skip: int = 0,
    ) -> Sequence[Tuple[Insight, Investor]]:
        """
        Queries cross-client prioritised action queue for an advisor.
        Selects open insights across the advisor's book, filtering out currently snoozed items.
        Ordered by Severity (Critical > High > Medium > Low), priority_score DESC, affected_amount DESC.
        """
        now_utc = datetime.now(timezone.utc)

        # Include insights that are 'open' or 'acknowledged' (excluding dismissed or actively snoozed)
        stmt = (
            select(Insight, Investor)
            .join(Investor, Insight.investor_id == Investor.id)
            .where(
                Investor.advisor_id == advisor_id,
                Insight.status.in_(["open", "acknowledged"]),
                or_(
                    Insight.snoozed_until.is_(None),
                    Insight.snoozed_until <= now_utc,
                ),
            )
        )

        if severity:
            stmt = stmt.where(Insight.severity == severity.lower())

        if insight_type:
            stmt = stmt.where(Insight.insight_type == insight_type.lower())

        severity_rank = case(
            (Insight.severity == "critical", 1),
            (Insight.severity == "high", 2),
            (Insight.severity == "medium", 3),
            (Insight.severity == "low", 4),
            else_=5,
        )

        stmt = stmt.order_by(
            severity_rank.asc(),
            Insight.priority_score.desc(),
            Insight.affected_amount.desc(),
        ).offset(skip).limit(limit)

        result = await self.session.execute(stmt)
        return result.all()
