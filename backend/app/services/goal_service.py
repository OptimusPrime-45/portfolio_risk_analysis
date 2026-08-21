import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import List, Optional

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engine.contracts import GoalContext
from app.models.goal import Goal
from app.schemas.goal import (
    GoalCreate,
    GoalListResponse,
    GoalResponse,
    GoalUpdate,
)
from app.services.audit_service import AuditService


#: Average days per year including leap years - used to convert a target date
#: into the whole-year horizon the scenario engine steps over.
_DAYS_PER_YEAR = 365.25


class GoalService:
    """
    Goal capture for the advisor-run onboarding flow.

    The investor role does not maintain these in the MVP; the advisor enters them
    while onboarding a client. Goals are the input without which nothing
    downstream - probability, candidate pricing, triage ranking - has anything to
    reason about.
    """

    def __init__(self, session: AsyncSession):
        self.session = session

    # -----------------------------------------------------------------------
    # Reads
    # -----------------------------------------------------------------------

    async def list_goals(
        self,
        investor_id: uuid.UUID,
        include_inactive: bool = False,
    ) -> GoalListResponse:
        stmt = select(Goal).where(Goal.investor_id == investor_id)
        if not include_inactive:
            stmt = stmt.where(Goal.is_active.is_(True))
        stmt = stmt.order_by(Goal.priority.asc(), Goal.target_date.asc())

        result = await self.session.execute(stmt)
        goals = result.scalars().all()
        items = [GoalResponse.model_validate(g) for g in goals]
        return GoalListResponse(items=items, total=len(items))

    async def get_primary_goal(self, investor_id: uuid.UUID) -> Optional[Goal]:
        """
        The goal the MVP ranks on.

        Returns None rather than raising: an investor without a goal must appear
        VISIBLY UNRANKED in the triage queue, never be silently sorted to the
        bottom (PRD metric M6). That decision belongs to the caller, not here.
        """
        stmt = (
            select(Goal)
            .where(
                Goal.investor_id == investor_id,
                Goal.is_active.is_(True),
            )
            .order_by(Goal.priority.asc(), Goal.target_date.asc())
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_goal_or_404(self, goal_id: uuid.UUID, investor_id: uuid.UUID) -> Goal:
        stmt = select(Goal).where(
            Goal.id == goal_id,
            Goal.investor_id == investor_id,
        )
        result = await self.session.execute(stmt)
        goal = result.scalar_one_or_none()
        if goal is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Goal not found for this investor",
            )
        return goal

    # -----------------------------------------------------------------------
    # Writes
    # -----------------------------------------------------------------------

    async def create_goal(
        self,
        investor_id: uuid.UUID,
        data: GoalCreate,
        actor_user_id: uuid.UUID,
        ip_address: Optional[str] = None,
    ) -> GoalResponse:
        await self._guard_primary_goal_conflict(investor_id, data.priority)

        try:
            goal = Goal(
                investor_id=investor_id,
                goal_type=data.goal_type.value,
                name=data.name,
                target_amount=data.target_amount,
                target_date=data.target_date,
                annual_contribution=data.annual_contribution,
                priority=data.priority,
                notes=data.notes,
                is_active=True,
                created_by=actor_user_id,
            )
            self.session.add(goal)
            await self.session.flush()

            await AuditService.log_action(
                db=self.session,
                actor_user_id=actor_user_id,
                action="CREATE_GOAL",
                entity_type="goal",
                entity_id=goal.id,
                before_json=None,
                after_json=self._audit_state(goal),
                ip_address=ip_address,
            )

            await self.session.commit()
            await self.session.refresh(goal)

            await self._trigger_reanalysis(investor_id)

            return GoalResponse.model_validate(goal)
        except Exception:
            await self.session.rollback()
            raise

    async def update_goal(
        self,
        goal_id: uuid.UUID,
        investor_id: uuid.UUID,
        data: GoalUpdate,
        actor_user_id: uuid.UUID,
        ip_address: Optional[str] = None,
    ) -> GoalResponse:
        goal = await self.get_goal_or_404(goal_id, investor_id)
        before_state = self._audit_state(goal)

        updates = data.model_dump(exclude_unset=True)

        if "target_date" in updates and updates["target_date"] is not None:
            if updates["target_date"] <= date.today():
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="target_date must be in the future",
                )

        new_priority = updates.get("priority", goal.priority)
        still_active = updates.get("is_active", goal.is_active)
        if still_active and new_priority != goal.priority:
            await self._guard_primary_goal_conflict(
                investor_id, new_priority, exclude_goal_id=goal.id
            )

        try:
            for field, value in updates.items():
                if field == "goal_type" and value is not None:
                    goal.goal_type = value.value if hasattr(value, "value") else value
                else:
                    setattr(goal, field, value)

            await AuditService.log_action(
                db=self.session,
                actor_user_id=actor_user_id,
                action="UPDATE_GOAL",
                entity_type="goal",
                entity_id=goal.id,
                before_json=before_state,
                after_json=self._audit_state(goal),
                ip_address=ip_address,
            )

            await self.session.commit()
            await self.session.refresh(goal)

            await self._trigger_reanalysis(investor_id)

            return GoalResponse.model_validate(goal)
        except Exception:
            await self.session.rollback()
            raise

    async def deactivate_goal(
        self,
        goal_id: uuid.UUID,
        investor_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        ip_address: Optional[str] = None,
    ) -> GoalResponse:
        """
        Soft delete only.

        Historical analysis runs reference the goal that produced their numbers,
        so a hard delete would orphan them - the same reasoning that makes rule
        definitions soft-delete-only when insights reference them.
        """
        goal = await self.get_goal_or_404(goal_id, investor_id)
        before_state = self._audit_state(goal)

        try:
            goal.is_active = False

            await AuditService.log_action(
                db=self.session,
                actor_user_id=actor_user_id,
                action="DEACTIVATE_GOAL",
                entity_type="goal",
                entity_id=goal.id,
                before_json=before_state,
                after_json=self._audit_state(goal),
                ip_address=ip_address,
            )

            await self.session.commit()
            await self.session.refresh(goal)

            await self._trigger_reanalysis(investor_id)

            return GoalResponse.model_validate(goal)
        except Exception:
            await self.session.rollback()
            raise

    async def _trigger_reanalysis(self, investor_id: uuid.UUID) -> None:
        """Trigger re-analysis on investor's primary portfolio if available."""
        try:
            from app.models.investor import Investor
            from app.models.portfolio import Portfolio
            from app.services.analysis_service import AnalysisService

            inv_stmt = select(Investor).where(Investor.id == investor_id)
            inv = (await self.session.execute(inv_stmt)).scalar_one_or_none()
            if not inv:
                return

            port_stmt = select(Portfolio).where(
                Portfolio.investor_id == investor_id,
                Portfolio.is_primary.is_(True),
            )
            port = (await self.session.execute(port_stmt)).scalar_one_or_none()
            if port:
                analysis_service = AnalysisService(self.session)
                await analysis_service.run_analysis(
                    portfolio_id=str(port.id),
                    advisor_id=str(inv.advisor_id),
                    trigger_type="goal_update",
                )
        except Exception:
            pass

    # -----------------------------------------------------------------------
    # Helpers
    # -----------------------------------------------------------------------

    async def _guard_primary_goal_conflict(
        self,
        investor_id: uuid.UUID,
        priority: int,
        exclude_goal_id: Optional[uuid.UUID] = None,
    ) -> None:
        """
        Return a clear 409 instead of letting the partial unique index raise a
        raw IntegrityError.
        """
        if priority != 1:
            return

        stmt = select(Goal).where(
            Goal.investor_id == investor_id,
            Goal.priority == 1,
            Goal.is_active.is_(True),
        )
        if exclude_goal_id:
            stmt = stmt.where(Goal.id != exclude_goal_id)

        result = await self.session.execute(stmt)
        if result.scalars().first() is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "This investor already has an active primary goal. "
                    "Demote or deactivate it before assigning priority 1."
                ),
            )

    @staticmethod
    def _audit_state(goal: Goal) -> dict:
        return {
            "goal_type": goal.goal_type,
            "target_amount": str(goal.target_amount),
            "target_date": goal.target_date.isoformat() if goal.target_date else None,
            "annual_contribution": str(goal.annual_contribution),
            "priority": goal.priority,
            "is_active": goal.is_active,
        }

    # -----------------------------------------------------------------------
    # Bridge to the pure scenario engine
    # -----------------------------------------------------------------------

    @staticmethod
    def horizon_years(target_date: date, as_of: date) -> int:
        """
        Whole years from as_of to target_date, never negative.

        The scenario engine steps annually, so a fractional horizon has nowhere
        to go. Rounding to nearest (rather than truncating) keeps an 11-month
        horizon from collapsing to zero and reporting certainty.
        """
        days = (target_date - as_of).days
        if days <= 0:
            return 0
        return max(0, round(days / _DAYS_PER_YEAR))

    @staticmethod
    def to_goal_context(goal: Goal, as_of: date) -> GoalContext:
        """Convert a persisted goal into the engine's pure contract."""
        return GoalContext(
            goal_id=str(goal.id),
            investor_id=str(goal.investor_id),
            goal_type=goal.goal_type,
            target_amount=Decimal(str(goal.target_amount)),
            target_date=goal.target_date,
            horizon_years=GoalService.horizon_years(goal.target_date, as_of),
            annual_contribution=Decimal(str(goal.annual_contribution)),
            priority=goal.priority,
        )

    @staticmethod
    def contribution_schedule(goal_context: GoalContext) -> List[Decimal]:
        """
        One contribution per year, applied at the END of each year.

        The engine takes a list rather than a scalar so that variable
        contribution schedules need no signature change later.
        """
        return [goal_context.annual_contribution] * goal_context.horizon_years
