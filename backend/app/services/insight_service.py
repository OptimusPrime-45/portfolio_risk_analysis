import uuid
from typing import List, Optional
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.insight import Insight
from app.models.user import User
from app.repositories.insight_repo import InsightRepository
from app.schemas.insight import (
    ActionQueueItemResponse,
    InsightActionCreate,
    InsightActionResponse,
    InsightDetailResponse,
    InsightHoldingResponse,
    InsightResponse,
)


class InsightService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.repo = InsightRepository(session)

    async def list_insights(
        self,
        current_user: User,
        investor_id: Optional[uuid.UUID] = None,
        portfolio_id: Optional[uuid.UUID] = None,
        analysis_run_id: Optional[uuid.UUID] = None,
        severity: Optional[str] = None,
        insight_type: Optional[str] = None,
        status_filter: Optional[str] = None,
        dimension: Optional[str] = None,
        limit: int = 50,
        skip: int = 0,
    ) -> List[InsightResponse]:
        """
        List insights with filters, scoped by role and permissions.
        """
        insights = await self.repo.get_insights(
            user=current_user,
            investor_id=investor_id,
            portfolio_id=portfolio_id,
            analysis_run_id=analysis_run_id,
            severity=severity,
            insight_type=insight_type,
            status=status_filter,
            dimension=dimension,
            limit=limit,
            skip=skip,
        )
        return [InsightResponse.model_validate(i) for i in insights]

    async def get_insight_detail(
        self,
        insight_id: uuid.UUID,
        current_user: User,
    ) -> InsightDetailResponse:
        """
        Retrieve full explainability payload and contributing holdings for an insight.
        """
        insight = await self.repo.get_insight_by_id(insight_id)
        if not insight:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Insight {insight_id} not found."
            )

        if not await self.repo.user_can_access_insight(insight, current_user):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: this insight belongs to another advisor's book."
            )

        holdings = []
        for ih in insight.holdings:
            inst_name = ih.holding.instrument.name if (ih.holding and ih.holding.instrument) else "Unknown Instrument"
            holdings.append(
                InsightHoldingResponse(
                    id=ih.id,
                    holding_id=ih.holding_id,
                    instrument_name=inst_name,
                    contribution_amount=ih.contribution_amount,
                    contribution_weight_pct=ih.contribution_weight_pct,
                )
            )

        actions = [
            InsightActionResponse.model_validate(a)
            for a in sorted(insight.actions, key=lambda a: a.created_at, reverse=True)
        ]

        return InsightDetailResponse(
            id=insight.id,
            analysis_run_id=insight.analysis_run_id,
            investor_id=insight.investor_id,
            rule_definition_id=insight.rule_definition_id,
            rule_config_id=insight.rule_config_id,
            insight_fingerprint=insight.insight_fingerprint,
            insight_type=insight.insight_type,
            title=insight.title,
            dimension=insight.dimension,
            dimension_value=insight.dimension_value,
            observed_value=insight.observed_value,
            observed_unit=insight.observed_unit,
            observed_amount=insight.observed_amount,
            threshold_value=insight.threshold_value,
            threshold_operator=insight.threshold_operator,
            threshold_source_scope=insight.threshold_source_scope,
            breach_magnitude=insight.breach_magnitude,
            affected_amount=insight.affected_amount,
            priority_score=insight.priority_score,
            severity=insight.severity,
            explanation_text=insight.explanation_text,
            suggested_action=insight.suggested_action,
            status=insight.status,
            snoozed_until=insight.snoozed_until,
            created_at=insight.created_at,
            evidence_json=insight.evidence_json or {},
            contributing_holdings=holdings,
            actions_history=actions,
        )

    async def record_action(
        self,
        insight_id: uuid.UUID,
        action_data: InsightActionCreate,
        current_user: User,
    ) -> InsightActionResponse:
        """
        Record advisor action (acknowledge, snooze, dismiss, mark_discussed, reopen)
        on an insight and update its state.
        """
        insight = await self.repo.get_insight_by_id(insight_id)
        if not insight:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Insight {insight_id} not found."
            )

        if not await self.repo.user_can_access_insight(insight, current_user):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: this insight belongs to another advisor's book."
            )

        if action_data.action_type.lower() == "snooze" and not action_data.snooze_until:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Field 'snooze_until' is required when action_type is 'snooze'."
            )

        action_record = await self.repo.apply_action(
            insight=insight,
            user=current_user,
            action_type=action_data.action_type,
            note=action_data.note,
            snooze_until=action_data.snooze_until,
        )
        return InsightActionResponse.model_validate(action_record)

    async def get_action_queue(
        self,
        current_user: User,
        severity: Optional[str] = None,
        insight_type: Optional[str] = None,
        limit: int = 50,
        skip: int = 0,
    ) -> List[ActionQueueItemResponse]:
        """
        Assemble the prioritised cross-client Action Queue for an advisor.
        """
        advisor_id = current_user.id if current_user.role == "advisor" else None
        items = await self.repo.get_action_queue(
            advisor_id=advisor_id,
            severity=severity,
            insight_type=insight_type,
            limit=limit,
            skip=skip,
        )

        queue_items = []
        for insight, investor in items:
            queue_items.append(
                ActionQueueItemResponse(
                    insight_id=insight.id,
                    investor_id=investor.id,
                    client_code=investor.client_code,
                    client_name=investor.full_name,
                    risk_category=investor.risk_category,
                    title=insight.title,
                    dimension=insight.dimension,
                    dimension_value=insight.dimension_value,
                    severity=insight.severity,
                    priority_score=insight.priority_score,
                    affected_amount=insight.affected_amount,
                    explanation_text=insight.explanation_text,
                    suggested_action=insight.suggested_action,
                    status=insight.status,
                    created_at=insight.created_at,
                )
            )

        return queue_items
