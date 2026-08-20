import uuid
from typing import List, Optional, Sequence

from sqlalchemy import select, or_, and_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.config import (
    RuleDefinition,
    RuleConfig,
    SeverityBand,
    ScoringSetting,
    ModelAllocation
)


class ConfigRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_applicable_rules(
        self,
        investor_id: str,
        advisor_id: str,
        segment: str,
        risk_category: str
    ) -> Sequence[RuleDefinition]:
        """
        Fetches all active RuleDefinitions and eager-loads RuleConfigs.
        Scope-based precedence resolution is performed by ConfigResolver.
        """
        stmt = (
            select(RuleDefinition)
            .options(
                selectinload(RuleDefinition.configs)
            )
            .where(RuleDefinition.is_active.is_(True))
        )
        
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_scoring_settings(self, advisor_id: str) -> ScoringSetting:
        """
        Fetches the global scoring weights and normalisation caps.
        Prefers an advisor-level override if it exists, otherwise falls back to global.
        """
        adv_uuid = uuid.UUID(advisor_id)
        
        stmt = (
            select(ScoringSetting)
            .where(
                ScoringSetting.is_active.is_(True),
                or_(
                    ScoringSetting.scope_type == "global",
                    and_(ScoringSetting.scope_type == "advisor", ScoringSetting.scope_ref_id == adv_uuid)
                )
            )
            # Order by scope_type so 'advisor' (starts with 'a') sorts before 'global' (starts with 'g')
            # giving us the advisor override first if it exists.
            .order_by(ScoringSetting.scope_type.asc())
            .limit(1)
        )
        
        result = await self.session.execute(stmt)
        setting = result.scalar_one_or_none()
        
        if not setting:
            raise RuntimeError("CRITICAL: No active global scoring settings found in the database.")
            
        return setting

    async def get_severity_bands(self) -> Sequence[SeverityBand]:
        """
        Fetches severity bands (Critical, High, Medium, Low) for priority score mapping.
        """
        stmt = select(SeverityBand).order_by(SeverityBand.sort_order.asc())
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_model_allocations(self, model_portfolio_id: str) -> Sequence[ModelAllocation]:
        """
        Fetches the target asset allocation bands for a given model portfolio.
        Required if the ASSET_ALLOCATION_MISMATCH rule fires.
        """
        stmt = (
            select(ModelAllocation)
            .where(ModelAllocation.model_portfolio_id == uuid.UUID(model_portfolio_id))
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()