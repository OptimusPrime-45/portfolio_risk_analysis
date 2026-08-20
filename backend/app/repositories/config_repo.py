import uuid
from datetime import datetime, timezone
from typing import List, Optional, Sequence

from sqlalchemy import select, or_, and_, desc
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.config import (
    RuleDefinition,
    RuleConfig,
    SeverityBand,
    ScoringSetting,
    ModelPortfolio,
    ModelAllocation,
)


class ConfigRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_all_rule_definitions(
        self,
        is_active: Optional[bool] = None,
    ) -> Sequence[RuleDefinition]:
        """
        Fetches all RuleDefinitions ordered deterministically by code.
        Optional filter by is_active status.
        """
        stmt = select(RuleDefinition)
        if is_active is not None:
            stmt = stmt.where(RuleDefinition.is_active.is_(is_active))
        stmt = stmt.order_by(RuleDefinition.code.asc())
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_rule_definition_by_code(self, code: str) -> Optional[RuleDefinition]:
        """
        Fetch a single RuleDefinition by its unique code.
        """
        stmt = select(RuleDefinition).where(RuleDefinition.code == code)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def create_rule_definition(self, rule: RuleDefinition) -> RuleDefinition:
        """
        Persist a new RuleDefinition.
        """
        self.session.add(rule)
        await self.session.flush()
        return rule

    async def get_rule_configs(self, rule_definition_id: uuid.UUID) -> Sequence[RuleConfig]:
        """
        Fetch all RuleConfig versions for a specific RuleDefinition.
        Ordered by version descending and created_at descending.
        """
        stmt = (
            select(RuleConfig)
            .where(RuleConfig.rule_definition_id == rule_definition_id)
            .order_by(RuleConfig.scope_type.asc(), desc(RuleConfig.version), desc(RuleConfig.created_at))
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_active_rule_config_for_scope(
        self,
        rule_definition_id: uuid.UUID,
        scope_type: str,
        scope_ref_id: Optional[uuid.UUID] = None,
        scope_ref_key: Optional[str] = None,
    ) -> Optional[RuleConfig]:
        """
        Find currently active RuleConfig for a specific scope.
        """
        stmt = select(RuleConfig).where(
            RuleConfig.rule_definition_id == rule_definition_id,
            RuleConfig.scope_type == scope_type,
            RuleConfig.superseded_by_id.is_(None),
            RuleConfig.is_enabled.is_(True),
        )
        if scope_ref_id is not None:
            stmt = stmt.where(RuleConfig.scope_ref_id == scope_ref_id)
        if scope_ref_key is not None:
            stmt = stmt.where(RuleConfig.scope_ref_key == scope_ref_key)

        stmt = stmt.order_by(desc(RuleConfig.version)).limit(1)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def create_rule_config(self, config: RuleConfig) -> RuleConfig:
        """
        Persist a new RuleConfig row.
        """
        self.session.add(config)
        await self.session.flush()
        return config

    async def get_applicable_rules(
        self,
        investor_id: str,
        advisor_id: str,
        segment: str,
        risk_category: str,
    ) -> Sequence[RuleDefinition]:
        """
        Fetches all active RuleDefinitions and eager-loads RuleConfigs.
        Scope-based precedence resolution is performed by ConfigResolver.
        """
        stmt = (
            select(RuleDefinition)
            .options(selectinload(RuleDefinition.configs))
            .where(RuleDefinition.is_active.is_(True))
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_all_model_portfolios(self) -> Sequence[ModelPortfolio]:
        """
        Fetch all model portfolios with their allocation bands.
        """
        stmt = (
            select(ModelPortfolio)
            .options(selectinload(ModelPortfolio.allocations))
            .order_by(ModelPortfolio.name.asc())
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_model_portfolio(self, model_portfolio_id: uuid.UUID) -> Optional[ModelPortfolio]:
        """
        Fetch a single model portfolio with allocations by ID.
        """
        stmt = (
            select(ModelPortfolio)
            .options(selectinload(ModelPortfolio.allocations))
            .where(ModelPortfolio.id == model_portfolio_id)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_global_scoring_setting(self) -> Optional[ScoringSetting]:
        """
        Fetch global scoring settings.
        """
        stmt = (
            select(ScoringSetting)
            .where(
                ScoringSetting.is_active.is_(True),
                ScoringSetting.scope_type == "global",
            )
            .order_by(desc(ScoringSetting.created_at))
            .limit(1)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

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
                    and_(ScoringSetting.scope_type == "advisor", ScoringSetting.scope_ref_id == adv_uuid),
                ),
            )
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
        """
        stmt = (
            select(ModelAllocation)
            .where(ModelAllocation.model_portfolio_id == uuid.UUID(model_portfolio_id))
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()