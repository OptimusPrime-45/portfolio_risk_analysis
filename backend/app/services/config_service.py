import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional
from fastapi import HTTPException, status
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.config import (
    RuleDefinition,
    RuleConfig,
    ModelPortfolio,
    ModelAllocation,
    ScoringSetting,
    SeverityBand,
)
from app.models.portfolio import PortfolioSnapshot, Holding
from app.models.analysis import PortfolioMetric
from app.models.insight import Insight
from app.repositories.config_repo import ConfigRepository
from app.schemas.admin import (
    ModelAllocationResponse,
    ModelPortfolioResponse,
    ModelPortfolioUpdateRequest,
    ScoringConfigResponse,
    ScoringConfigUpdateRequest,
    ScoringSettingResponse,
    SeverityBandResponse,
)
from app.schemas.rule import (
    RuleCreate,
    RuleDefinitionListResponse,
    RuleDefinitionResponse,
    RuleConfigCreate,
    RuleConfigListResponse,
    RuleConfigResponse,
    RulePreviewImpactRequest,
    RulePreviewImpactResponse,
)
from app.services.audit_service import AuditService


class ConfigService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.repo = ConfigRepository(session)

    # -----------------------------------------------------------------------
    # Rule Definitions
    # -----------------------------------------------------------------------

    async def list_rules(
        self,
        is_active: Optional[bool] = None,
    ) -> RuleDefinitionListResponse:
        rules = await self.repo.get_all_rule_definitions(is_active=is_active)
        items = [RuleDefinitionResponse.model_validate(rule) for rule in rules]
        return RuleDefinitionListResponse(
            items=items,
            total=len(items),
        )

    async def create_rule(
        self,
        data: RuleCreate,
        actor_user_id: uuid.UUID,
        ip_address: Optional[str] = None,
    ) -> RuleDefinitionResponse:
        existing = await self.repo.get_rule_definition_by_code(data.code)
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Rule with code '{data.code}' already exists",
            )

        rule = RuleDefinition(
            code=data.code,
            name=data.name,
            description=data.description,
            insight_type=data.insight_type,
            dimension=data.dimension,
            default_params_json=data.default_params_json,
            param_schema_json=data.param_schema_json,
            explanation_template=data.explanation_template,
            action_template=data.action_template,
            default_priority_weight=data.default_priority_weight,
            is_system=data.is_system,
            is_active=data.is_active,
        )

        try:
            created_rule = await self.repo.create_rule_definition(rule)
            await AuditService.log_action(
                db=self.session,
                actor_user_id=actor_user_id,
                action="CREATE_RULE",
                entity_type="rule_definition",
                entity_id=created_rule.id,
                after_json=data.model_dump(mode="json"),
                ip_address=ip_address,
            )
            await self.session.commit()
            return RuleDefinitionResponse.model_validate(created_rule)
        except Exception:
            await self.session.rollback()
            raise

    # -----------------------------------------------------------------------
    # Rule Configs (Versioned)
    # -----------------------------------------------------------------------

    async def list_rule_configs(self, code: str) -> RuleConfigListResponse:
        rule = await self.repo.get_rule_definition_by_code(code)
        if not rule:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Rule '{code}' not found",
            )

        configs = await self.repo.get_rule_configs(rule.id)
        items = [RuleConfigResponse.model_validate(c) for c in configs]
        return RuleConfigListResponse(
            rule_code=code,
            items=items,
            total=len(items),
        )

    async def create_or_version_rule_config(
        self,
        code: str,
        data: RuleConfigCreate,
        actor_user_id: uuid.UUID,
        ip_address: Optional[str] = None,
    ) -> RuleConfigResponse:
        rule = await self.repo.get_rule_definition_by_code(code)
        if not rule:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Rule '{code}' not found",
            )

        now = datetime.now(timezone.utc)
        current_active = await self.repo.get_active_rule_config_for_scope(
            rule_definition_id=rule.id,
            scope_type=data.scope_type,
            scope_ref_id=data.scope_ref_id,
            scope_ref_key=data.scope_ref_key,
        )

        new_version = (current_active.version + 1) if current_active else 1
        before_state = None

        try:
            new_config = RuleConfig(
                rule_definition_id=rule.id,
                scope_type=data.scope_type,
                scope_ref_id=data.scope_ref_id,
                scope_ref_key=data.scope_ref_key,
                params_json=data.params_json,
                priority_weight=data.priority_weight or rule.default_priority_weight,
                min_opportunity_amount=data.min_opportunity_amount,
                is_enabled=data.is_enabled,
                version=new_version,
                effective_from=now,
                created_by=actor_user_id,
            )

            created_config = await self.repo.create_rule_config(new_config)

            if current_active:
                before_state = {
                    "id": str(current_active.id),
                    "version": current_active.version,
                    "params_json": current_active.params_json,
                    "is_enabled": current_active.is_enabled,
                }
                current_active.superseded_by_id = created_config.id

            await AuditService.log_action(
                db=self.session,
                actor_user_id=actor_user_id,
                action="VERSION_RULE_CONFIG",
                entity_type="rule_config",
                entity_id=created_config.id,
                before_json=before_state,
                after_json={
                    "rule_code": code,
                    "version": new_version,
                    "scope_type": data.scope_type,
                    "params_json": data.params_json,
                    "is_enabled": data.is_enabled,
                },
                ip_address=ip_address,
            )

            await self.session.commit()
            return RuleConfigResponse.model_validate(created_config)
        except Exception:
            await self.session.rollback()
            raise

    # -----------------------------------------------------------------------
    # Model Portfolios
    # -----------------------------------------------------------------------

    async def list_model_portfolios(self) -> List[ModelPortfolioResponse]:
        models = await self.repo.get_all_model_portfolios()
        return [ModelPortfolioResponse.model_validate(m) for m in models]

    async def update_model_portfolio(
        self,
        data: ModelPortfolioUpdateRequest,
        actor_user_id: uuid.UUID,
        ip_address: Optional[str] = None,
    ) -> ModelPortfolioResponse:
        model = await self.repo.get_model_portfolio(data.model_portfolio_id)
        if not model:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Model portfolio not found",
            )

        if not data.allocations:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Allocations list cannot be empty",
            )

        seen_classes = set()
        total_target = Decimal("0")

        for alloc in data.allocations:
            if alloc.asset_class in seen_classes:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Duplicate asset class: {alloc.asset_class}",
                )
            seen_classes.add(alloc.asset_class)

            if not (alloc.min_pct <= alloc.target_pct <= alloc.max_pct):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Invalid allocation for {alloc.asset_class}: min_pct ({alloc.min_pct}) <= target_pct ({alloc.target_pct}) <= max_pct ({alloc.max_pct}) required",
                )
            total_target += alloc.target_pct

        if abs(total_target - Decimal("100")) > Decimal("0.01"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Target allocation percentages must sum to 100. Current sum: {total_target}%",
            )

        before_state = {
            "name": model.name,
            "version": model.version,
            "allocations": [
                {
                    "asset_class": a.asset_class,
                    "min_pct": str(a.min_pct),
                    "target_pct": str(a.target_pct),
                    "max_pct": str(a.max_pct),
                }
                for a in model.allocations
            ],
        }

        try:
            if data.name:
                model.name = data.name
            if data.description is not None:
                model.description = data.description

            model.version += 1
            model.updated_at = datetime.now(timezone.utc)

            # Clear old allocations and insert new ones
            await self.session.execute(
                delete(ModelAllocation).where(ModelAllocation.model_portfolio_id == model.id)
            )

            for alloc in data.allocations:
                new_alloc = ModelAllocation(
                    model_portfolio_id=model.id,
                    asset_class=alloc.asset_class,
                    min_pct=alloc.min_pct,
                    target_pct=alloc.target_pct,
                    max_pct=alloc.max_pct,
                )
                self.session.add(new_alloc)

            await self.session.flush()

            after_state = {
                "name": model.name,
                "version": model.version,
                "allocations": [
                    {
                        "asset_class": a.asset_class,
                        "min_pct": str(a.min_pct),
                        "target_pct": str(a.target_pct),
                        "max_pct": str(a.max_pct),
                    }
                    for a in data.allocations
                ],
            }

            await AuditService.log_action(
                db=self.session,
                actor_user_id=actor_user_id,
                action="UPDATE_MODEL_PORTFOLIO",
                entity_type="model_portfolio",
                entity_id=model.id,
                before_json=before_state,
                after_json=after_state,
                ip_address=ip_address,
            )

            await self.session.commit()
            updated_model = await self.repo.get_model_portfolio(model.id)
            return ModelPortfolioResponse.model_validate(updated_model)
        except Exception:
            await self.session.rollback()
            raise

    # -----------------------------------------------------------------------
    # Scoring Configuration & Severity Bands
    # -----------------------------------------------------------------------

    async def get_scoring_config(self) -> ScoringConfigResponse:
        setting = await self.repo.get_global_scoring_setting()
        if not setting:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Global scoring setting not found",
            )
        bands = await self.repo.get_severity_bands()
        return ScoringConfigResponse(
            settings=ScoringSettingResponse.model_validate(setting),
            severity_bands=[SeverityBandResponse.model_validate(b) for b in bands],
        )

    async def update_scoring_config(
        self,
        data: ScoringConfigUpdateRequest,
        actor_user_id: uuid.UUID,
        ip_address: Optional[str] = None,
    ) -> ScoringConfigResponse:
        weights_sum = data.settings.weight_breach + data.settings.weight_amount + data.settings.weight_rule
        if abs(weights_sum - Decimal("1.0")) > Decimal("0.001"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Scoring weights must sum to 1.0. Current sum: {weights_sum}",
            )

        setting = await self.repo.get_global_scoring_setting()
        if not setting:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Global scoring setting not found",
            )

        before_state: Dict[str, Any] = {
            "weight_breach": str(setting.weight_breach),
            "weight_amount": str(setting.weight_amount),
            "weight_rule": str(setting.weight_rule),
            "amount_normalisation_cap": str(setting.amount_normalisation_cap),
        }

        try:
            setting.weight_breach = data.settings.weight_breach
            setting.weight_amount = data.settings.weight_amount
            setting.weight_rule = data.settings.weight_rule
            setting.amount_normalisation_cap = data.settings.amount_normalisation_cap
            setting.health_formula_version = data.settings.health_formula_version
            setting.updated_at = datetime.now(timezone.utc)

            if data.severity_bands is not None:
                sorted_bands = sorted(data.severity_bands, key=lambda b: b.sort_order)
                for i, band_item in enumerate(sorted_bands):
                    if band_item.min_score >= band_item.max_score:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Severity band '{band_item.name}' min_score ({band_item.min_score}) must be less than max_score ({band_item.max_score})",
                        )
                    if i > 0 and band_item.min_score < sorted_bands[i - 1].max_score:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Severity band '{band_item.name}' overlaps with preceding band",
                        )

                await self.session.execute(delete(SeverityBand))
                for band_item in sorted_bands:
                    new_band = SeverityBand(
                        name=band_item.name,
                        min_score=band_item.min_score,
                        max_score=band_item.max_score,
                        health_deduction=band_item.health_deduction,
                        colour_token=band_item.colour_token,
                        sort_order=band_item.sort_order,
                    )
                    self.session.add(new_band)

            await self.session.flush()

            after_state = {
                "weight_breach": str(setting.weight_breach),
                "weight_amount": str(setting.weight_amount),
                "weight_rule": str(setting.weight_rule),
                "amount_normalisation_cap": str(setting.amount_normalisation_cap),
            }

            await AuditService.log_action(
                db=self.session,
                actor_user_id=actor_user_id,
                action="UPDATE_SCORING_CONFIG",
                entity_type="scoring_setting",
                entity_id=setting.id,
                before_json=before_state,
                after_json=after_state,
                ip_address=ip_address,
            )

            await self.session.commit()
            return await self.get_scoring_config()
        except Exception:
            await self.session.rollback()
            raise

    # -----------------------------------------------------------------------
    # Preview Rule Impact (Read / Compute only)
    # -----------------------------------------------------------------------

    async def preview_rule_impact(
        self,
        code: str,
        data: RulePreviewImpactRequest,
    ) -> RulePreviewImpactResponse:
        rule = await self.repo.get_rule_definition_by_code(code)
        if not rule:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Rule '{code}' not found",
            )

        active_config = await self.repo.get_active_rule_config_for_scope(
            rule_definition_id=rule.id,
            scope_type=data.scope_type or "global",
            scope_ref_id=data.scope_ref_id,
            scope_ref_key=data.scope_ref_key,
        )

        current_params = active_config.params_json if active_config else rule.default_params_json
        proposed_params = data.params_json

        # Query latest snapshots across all portfolios
        snap_stmt = select(PortfolioSnapshot).where(PortfolioSnapshot.is_latest.is_(True))
        snapshots = list((await self.session.execute(snap_stmt)).scalars().all())

        affected_portfolios = 0
        new_insights = 0
        resolved_insights = 0
        insights_would_change = 0

        # Evaluate impact depending on rule code
        if code == "SECTOR_CONCENTRATION":
            curr_thresh = Decimal(str(current_params.get("max_sector_pct", 30)))
            prop_thresh = Decimal(str(proposed_params.get("max_sector_pct", 30)))

            for snap in snapshots:
                metric_stmt = select(PortfolioMetric).where(
                    PortfolioMetric.snapshot_id == snap.id,
                    PortfolioMetric.dimension_type == "sector",
                )
                metrics = (await self.session.execute(metric_stmt)).scalars().all()
                portfolio_affected = False

                for m in metrics:
                    had_breach = m.weight_pct > curr_thresh
                    will_breach = m.weight_pct > prop_thresh

                    if not had_breach and will_breach:
                        new_insights += 1
                        insights_would_change += 1
                        portfolio_affected = True
                    elif had_breach and not will_breach:
                        resolved_insights += 1
                        insights_would_change += 1
                        portfolio_affected = True
                    elif had_breach and will_breach and curr_thresh != prop_thresh:
                        insights_would_change += 1
                        portfolio_affected = True

                if portfolio_affected:
                    affected_portfolios += 1

        elif code == "SINGLE_STOCK_CONCENTRATION":
            curr_thresh = Decimal(str(current_params.get("max_stock_pct", 15)))
            prop_thresh = Decimal(str(proposed_params.get("max_stock_pct", 15)))

            for snap in snapshots:
                holdings_stmt = select(Holding).where(Holding.snapshot_id == snap.id)
                holdings = (await self.session.execute(holdings_stmt)).scalars().all()
                portfolio_affected = False

                for h in holdings:
                    had_breach = h.weight_pct > curr_thresh
                    will_breach = h.weight_pct > prop_thresh

                    if not had_breach and will_breach:
                        new_insights += 1
                        insights_would_change += 1
                        portfolio_affected = True
                    elif had_breach and not will_breach:
                        resolved_insights += 1
                        insights_would_change += 1
                        portfolio_affected = True
                    elif had_breach and will_breach and curr_thresh != prop_thresh:
                        insights_would_change += 1
                        portfolio_affected = True

                if portfolio_affected:
                    affected_portfolios += 1

        elif code == "IDLE_CASH":
            curr_thresh = Decimal(str(current_params.get("max_idle_cash_pct", 10)))
            prop_thresh = Decimal(str(proposed_params.get("max_idle_cash_pct", 10)))

            for snap in snapshots:
                cash_pct = (snap.cash_balance / snap.total_current_value * 100) if snap.total_current_value > 0 else Decimal("0")
                had_breach = cash_pct > curr_thresh
                will_breach = cash_pct > prop_thresh

                if not had_breach and will_breach:
                    new_insights += 1
                    insights_would_change += 1
                    affected_portfolios += 1
                elif had_breach and not will_breach:
                    resolved_insights += 1
                    insights_would_change += 1
                    affected_portfolios += 1
                elif had_breach and will_breach and curr_thresh != prop_thresh:
                    insights_would_change += 1
                    affected_portfolios += 1
        else:
            # Fallback for generic/custom rules: compare existing insight counts
            insight_stmt = select(Insight).where(
                Insight.rule_definition_id == rule.id,
                Insight.status == "open",
            )
            existing_insights = (await self.session.execute(insight_stmt)).scalars().all()
            if current_params != proposed_params:
                insights_would_change = len(existing_insights)
                affected_portfolios = len(set(i.investor_id for i in existing_insights))

        return RulePreviewImpactResponse(
            rule_code=code,
            current_configuration=current_params,
            proposed_configuration=proposed_params,
            affected_portfolios=affected_portfolios,
            insights_would_change=insights_would_change,
            new_insights=new_insights,
            resolved_insights=resolved_insights,
        )


RuleService = ConfigService
