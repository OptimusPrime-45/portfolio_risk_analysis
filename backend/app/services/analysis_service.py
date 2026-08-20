import hashlib
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, List

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

import app.engine.rules  # Ensures rule classes are discovered and registered
from app.engine.config_resolver import ConfigResolver
from app.engine.contracts import InsightType
from app.engine.metrics.aggregator import MetricsAggregator
from app.engine.rules.registry import get_all_rules
from app.engine.scoring.health_score import HealthScoreCalculator
from app.engine.scoring.prioritiser import Prioritiser, ScoringParams, SeverityBandDef
from app.models.analysis import AnalysisRun, PortfolioMetric
from app.models.insight import Insight, InsightHolding
from app.models.user import User
from app.repositories.analysis_repo import AnalysisRepository
from app.repositories.config_repo import ConfigRepository
from app.repositories.portfolio_repo import PortfolioRepository
from app.schemas.analysis import (
    AnalysisCompareResponse,
    AnalysisRunDetailResponse,
    AnalysisRunResponse,
    InsightSummaryItem,
    PortfolioMetricResponse,
)


class AnalysisService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.portfolio_repo = PortfolioRepository(session)
        self.config_repo = ConfigRepository(session)

    async def run_analysis(
        self, 
        portfolio_id: str, 
        advisor_id: str, 
        trigger_type: str = "manual"
    ) -> uuid.UUID:
        """
        Executes the end-to-end deterministic analysis pipeline.
        Returns the ID of the generated AnalysisRun.
        """
        start_time = datetime.now(timezone.utc)
        
        # ---------------------------------------------------------
        # STEP 1: Data Retrieval (Database I/O)
        # ---------------------------------------------------------
        # Fetch pure contexts
        portfolio_ctx, investor_ctx = await self.portfolio_repo.get_analysis_contexts(
            uuid.UUID(portfolio_id)
        )
        
        # Fetch raw config ORM objects
        rule_defs = await self.config_repo.get_applicable_rules(
            investor_id=investor_ctx.investor_id,
            advisor_id=advisor_id,
            segment=investor_ctx.segment,
            risk_category=investor_ctx.risk_category
        )
        db_scoring_settings = await self.config_repo.get_scoring_settings(advisor_id)
        db_severity_bands = await self.config_repo.get_severity_bands()

        # Translate ORM configs to pure dataclasses for the engine
        scoring_params = ScoringParams(
            weight_breach=db_scoring_settings.weight_breach,
            weight_amount=db_scoring_settings.weight_amount,
            weight_rule=db_scoring_settings.weight_rule,
            amount_normalisation_cap=db_scoring_settings.amount_normalisation_cap,
        )
        severity_bands = [
            SeverityBandDef(
                name=b.name, min_score=b.min_score, max_score=b.max_score, 
                health_deduction=b.health_deduction, colour_token=b.colour_token
            ) for b in db_severity_bands
        ]

        # ---------------------------------------------------------
        # STEP 2 & 3: Normalisation & Config Resolution (Pure Engine)
        # ---------------------------------------------------------
        MetricsAggregator.calculate_aggregates(portfolio_ctx)

        resolved_configs = {}
        for r_def in rule_defs:
            resolved_configs[r_def.code] = ConfigResolver.resolve(
                rule_def=r_def,
                investor_ctx=investor_ctx,
                advisor_id=advisor_id
            )

        # Generate a combined fingerprint for the entire run
        combined_hash = "".join(sorted([c.config_fingerprint for c in resolved_configs.values()]))
        run_fingerprint = hashlib.sha256(combined_hash.encode("utf-8")).hexdigest()

        # ---------------------------------------------------------
        # STEP 4: Rule Execution (Pure Engine)
        # ---------------------------------------------------------
        registry = get_all_rules()
        raw_findings = []
        
        for r_def in rule_defs:
            rule_class = registry.get(r_def.code)
            if not rule_class:
                continue # Skip if rule is defined in DB but code plugin is missing
                
            rule_instance = rule_class()
            config = resolved_configs[r_def.code]
            
            # Execute the deterministic logic
            findings = rule_instance.evaluate(
                context=portfolio_ctx, 
                investor=investor_ctx, 
                config=config
            )
            raw_findings.extend(findings)

        # ---------------------------------------------------------
        # STEP 5: Scoring & Prioritisation (Pure Engine)
        # ---------------------------------------------------------
        scored_findings = Prioritiser.score_findings(
            findings=raw_findings,
            configs=resolved_configs,
            params=scoring_params,
            bands=severity_bands
        )
        
        health_score, health_breakdown = HealthScoreCalculator.calculate(
            scored_findings=scored_findings,
            bands=severity_bands
        )

        # ---------------------------------------------------------
        # STEP 6: Metrics Calculation (De-duplication)
        # ---------------------------------------------------------
        total_opp_amount = Decimal("0")
        at_risk_holding_ids = set()
        at_risk_holdings_value = Decimal("0")

        for sf in scored_findings:
            if sf.finding.insight_type == InsightType.OPPORTUNITY:
                total_opp_amount += sf.finding.affected_amount
            elif sf.finding.insight_type == InsightType.RISK:
                # Deduplicate overlapping risk holdings so we don't double count the ₹ at risk
                if sf.finding.contributing_holdings:
                    for ch in sf.finding.contributing_holdings:
                        if ch.holding_id not in at_risk_holding_ids:
                            at_risk_holding_ids.add(ch.holding_id)
                            at_risk_holdings_value += ch.value
                else:
                    # Portfolio-level risk with no individual contributing holdings
                    at_risk_holdings_value += sf.finding.affected_amount

        # ---------------------------------------------------------
        # STEP 7: Persistence (Database I/O)
        # ---------------------------------------------------------
        # 7a. Create the AnalysisRun
        run_id = uuid.uuid4()
        end_time = datetime.now(timezone.utc)
        duration_ms = int((end_time - start_time).total_seconds() * 1000)

        analysis_run = AnalysisRun(
            id=run_id,
            portfolio_id=uuid.UUID(portfolio_ctx.portfolio_id),
            snapshot_id=uuid.UUID(portfolio_ctx.snapshot_id),
            triggered_by=uuid.UUID(advisor_id),
            trigger_type=trigger_type,
            config_fingerprint=run_fingerprint,
            status="success",
            started_at=start_time,
            completed_at=end_time,
            duration_ms=duration_ms,
            insights_count=len(scored_findings),
            total_amount_at_risk=at_risk_holdings_value,
            total_opportunity_amount=total_opp_amount,
            health_score=health_score
        )
        self.session.add(analysis_run)

        # 7b. Persist Portfolio Metrics (clear existing metrics for this snapshot first if any)
        snapshot_uuid = uuid.UUID(portfolio_ctx.snapshot_id)
        await self.session.execute(
            delete(PortfolioMetric).where(PortfolioMetric.snapshot_id == snapshot_uuid)
        )

        for ac, weight in portfolio_ctx.weights_by_asset_class.items():
            self.session.add(PortfolioMetric(
                snapshot_id=snapshot_uuid,
                dimension_type="asset_class",
                dimension_value=ac,
                invested_value=Decimal("0"),
                current_value=((weight / Decimal("100")) * portfolio_ctx.total_current_value).quantize(Decimal("0.01")),
                weight_pct=weight,
                holdings_count=len([h for h in portfolio_ctx.holdings if h.asset_class == ac])
            ))
            
        for sec, weight in portfolio_ctx.weights_by_sector.items():
            self.session.add(PortfolioMetric(
                snapshot_id=snapshot_uuid,
                dimension_type="sector",
                dimension_value=sec,
                invested_value=Decimal("0"),
                current_value=((weight / Decimal("100")) * portfolio_ctx.total_current_value).quantize(Decimal("0.01")),
                weight_pct=weight,
                holdings_count=len([h for h in portfolio_ctx.holdings if h.sector == sec])
            ))

        # 7c. Persist Insights & InsightHoldings
        rule_def_map = {r.code: r.id for r in rule_defs}

        for sf in scored_findings:
            f = sf.finding
            
            # The insight_fingerprint ensures idempotency across runs
            insight_fingerprint = f"{f.rule_code}:{f.dimension.value}:{f.dimension_value}"
            
            explanation_text = f.evidence.get("why", f"Breach detected for {f.dimension_value} based on portfolio configuration.")
            suggested_action = (
                f"Discuss adjusting exposure to {f.dimension_value}."
                if sf.severity in ["high", "critical"]
                else f"Review {f.dimension_value} at next client check-in."
            )

            # Determine matched rule_config_id
            resolved_cfg = resolved_configs.get(f.rule_code)
            matched_config_id = None
            if resolved_cfg and resolved_cfg.rule_config_id:
                matched_config_id = uuid.UUID(resolved_cfg.rule_config_id)
            else:
                for db_def in rule_defs:
                    if db_def.code == f.rule_code and db_def.configs:
                        matched_config_id = db_def.configs[0].id
                        break

            if not matched_config_id:
                # If no config is present in DB, find any active config as fallback
                for db_def in rule_defs:
                    if db_def.configs:
                        matched_config_id = db_def.configs[0].id
                        break

            insight = Insight(
                id=uuid.uuid4(),
                analysis_run_id=run_id,
                investor_id=uuid.UUID(investor_ctx.investor_id),
                rule_definition_id=rule_def_map[f.rule_code],
                rule_config_id=matched_config_id,
                insight_fingerprint=insight_fingerprint,
                insight_type=f.insight_type.value,
                title=f"{f.rule_code.replace('_', ' ').title()}",
                dimension=f.dimension.value,
                dimension_value=f.dimension_value,
                observed_value=f.observed_value,
                observed_unit=f.observed_unit,
                observed_amount=Decimal(str(f.evidence.get("observed", {}).get("amount", 0))),
                threshold_value=f.threshold_value,
                threshold_operator=f.threshold_operator.value,
                threshold_source_scope=f.evidence.get("threshold", {}).get("source_scope", "global"),
                breach_magnitude=f.breach_magnitude,
                affected_amount=f.affected_amount,
                priority_score=sf.priority_score,
                severity=sf.severity,
                explanation_text=explanation_text,
                suggested_action=suggested_action,
                evidence_json=f.evidence,
                status="open"
            )
            self.session.add(insight)

            # Persist contributing holdings links
            for ch in f.contributing_holdings:
                insight_holding = InsightHolding(
                    insight_id=insight.id,
                    holding_id=uuid.UUID(ch.holding_id),
                    contribution_amount=ch.value,
                    contribution_weight_pct=ch.weight_pct
                )
                self.session.add(insight_holding)

        # Commit the transaction
        await self.session.commit()
        return run_id

    async def get_analysis_run(
        self,
        run_id: uuid.UUID,
        current_user: User,
    ) -> AnalysisRunDetailResponse:
        """
        Fetch details of an AnalysisRun including metrics, with ownership check.
        """
        analysis_repo = AnalysisRepository(self.session)
        run = await analysis_repo.get_run_by_id(run_id)

        if not run:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Analysis run {run_id} not found."
            )

        if not AnalysisRepository.user_has_access(run, current_user):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: this analysis run belongs to another advisor's book."
            )

        metrics = []
        if run.snapshot and run.snapshot.metrics:
            metrics = [
                PortfolioMetricResponse.model_validate(m)
                for m in run.snapshot.metrics
            ]

        return AnalysisRunDetailResponse(
            run=AnalysisRunResponse.model_validate(run),
            metrics=metrics
        )

    async def compare_analysis_runs(
        self,
        base_run_id: uuid.UUID,
        target_run_id: uuid.UUID,
        current_user: User,
    ) -> AnalysisCompareResponse:
        """
        Compares two analysis runs (Before vs After) for Demo Scenario 15.
        Computes health delta, totals deltas, severity count breakdown,
        and categorizes insights into resolved, new, and persisting.
        """
        analysis_repo = AnalysisRepository(self.session)
        base_run = await analysis_repo.get_run_with_insights(base_run_id)
        target_run = await analysis_repo.get_run_with_insights(target_run_id)

        if not base_run:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Base analysis run {base_run_id} not found."
            )

        if not target_run:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Target analysis run {target_run_id} not found."
            )

        if not AnalysisRepository.user_has_access(base_run, current_user) or not AnalysisRepository.user_has_access(target_run, current_user):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied to one or both analysis runs."
            )

        # Health score delta
        health_before = base_run.health_score
        health_after = target_run.health_score
        health_delta = None
        if health_before is not None and health_after is not None:
            health_delta = health_after - health_before

        # Totals deltas
        at_risk_delta = target_run.total_amount_at_risk - base_run.total_amount_at_risk
        opp_delta = target_run.total_opportunity_amount - base_run.total_opportunity_amount

        # Severity breakdown
        counts_before: Dict[str, int] = {"critical": 0, "high": 0, "medium": 0, "low": 0}
        counts_after: Dict[str, int] = {"critical": 0, "high": 0, "medium": 0, "low": 0}

        for i in base_run.insights:
            sev = (i.severity or "low").lower()
            counts_before[sev] = counts_before.get(sev, 0) + 1

        for i in target_run.insights:
            sev = (i.severity or "low").lower()
            counts_after[sev] = counts_after.get(sev, 0) + 1

        # Insights diff by fingerprint
        base_map = {i.insight_fingerprint: i for i in base_run.insights}
        target_map = {i.insight_fingerprint: i for i in target_run.insights}

        resolved_insights = [
            InsightSummaryItem(
                id=i.id,
                insight_fingerprint=i.insight_fingerprint,
                rule_code=i.title,
                title=i.title,
                dimension=i.dimension,
                dimension_value=i.dimension_value,
                severity=i.severity,
                priority_score=i.priority_score,
                affected_amount=i.affected_amount,
                status="resolved",
            )
            for fp, i in base_map.items()
            if fp not in target_map
        ]

        new_insights = [
            InsightSummaryItem(
                id=i.id,
                insight_fingerprint=i.insight_fingerprint,
                rule_code=i.title,
                title=i.title,
                dimension=i.dimension,
                dimension_value=i.dimension_value,
                severity=i.severity,
                priority_score=i.priority_score,
                affected_amount=i.affected_amount,
                status=i.status,
            )
            for fp, i in target_map.items()
            if fp not in base_map
        ]

        persisting_insights = [
            InsightSummaryItem(
                id=i.id,
                insight_fingerprint=i.insight_fingerprint,
                rule_code=i.title,
                title=i.title,
                dimension=i.dimension,
                dimension_value=i.dimension_value,
                severity=i.severity,
                priority_score=i.priority_score,
                affected_amount=i.affected_amount,
                status=i.status,
            )
            for fp, i in target_map.items()
            if fp in base_map
        ]

        return AnalysisCompareResponse(
            base_run_id=base_run.id,
            target_run_id=target_run.id,
            health_score_before=health_before,
            health_score_after=health_after,
            health_score_delta=health_delta,
            total_amount_at_risk_before=base_run.total_amount_at_risk,
            total_amount_at_risk_after=target_run.total_amount_at_risk,
            total_amount_at_risk_delta=at_risk_delta,
            total_opportunity_amount_before=base_run.total_opportunity_amount,
            total_opportunity_amount_after=target_run.total_opportunity_amount,
            total_opportunity_amount_delta=opp_delta,
            severity_counts_before=counts_before,
            severity_counts_after=counts_after,
            resolved_insights=resolved_insights,
            new_insights=new_insights,
            persisting_insights=persisting_insights,
            config_fingerprint_before=base_run.config_fingerprint,
            config_fingerprint_after=target_run.config_fingerprint,
            config_fingerprint_changed=(base_run.config_fingerprint != target_run.config_fingerprint),
        )