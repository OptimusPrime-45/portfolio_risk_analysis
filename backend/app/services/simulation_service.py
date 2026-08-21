import uuid
import copy
from typing import List
from decimal import Decimal
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.repositories.portfolio_repo import PortfolioRepository
from app.repositories.config_repo import ConfigRepository
from app.schemas.simulation import SimulationCreate, SimulationResponse
from app.engine.metrics.aggregator import MetricsAggregator
from app.engine.config_resolver import ConfigResolver
from app.engine.rules.registry import get_all_rules
from app.engine.scoring.prioritiser import Prioritiser, ScoringParams, SeverityBandDef
from app.engine.scoring.health_score import HealthScoreCalculator

from app.services.goal_service import GoalService
from app.services.assumption_service import AssumptionService
from app.engine.scenario.process import WealthProcess
from app.engine.scenario.simulator import project_monte_carlo
from app.engine.fingerprint import compose_run_fingerprint, goal_fingerprint_payload
from app.engine.scenario.seeding import derive_seed

class SimulationService:
    @staticmethod
    async def run_simulation(
        db: AsyncSession, 
        data: SimulationCreate, 
        current_user: User
    ) -> SimulationResponse:
        
        portfolio_repo = PortfolioRepository(db)
        config_repo = ConfigRepository(db)
        goal_service = GoalService(db)
        assumption_service = AssumptionService(db)
        
        # 1. Fetch the real unmutated context
        original_p_ctx, investor_ctx = await portfolio_repo.get_analysis_contexts(data.portfolio_id)
        
        # 2. Mutate the portfolio context for simulation
        mutated_p_ctx = copy.deepcopy(original_p_ctx)
        
        # Apply mutations
        for mutation in data.mutations:
            for holding in mutated_p_ctx.holdings:
                if holding.holding_id == str(mutation.holding_id):
                    if mutation.delta_value:
                        holding.current_value += Decimal(str(mutation.delta_value))
                        mutated_p_ctx.total_current_value += Decimal(str(mutation.delta_value))
                    break
        
        # Recalculate weights since values changed
        for holding in mutated_p_ctx.holdings:
            if mutated_p_ctx.total_current_value > 0:
                holding.weight_pct = (holding.current_value / mutated_p_ctx.total_current_value) * Decimal("100")
            else:
                holding.weight_pct = Decimal("0")
        
        # 3. Calculate metrics for both
        MetricsAggregator.calculate_aggregates(original_p_ctx)
        MetricsAggregator.calculate_aggregates(mutated_p_ctx)
        
        # 4. Fetch configs and resolve them
        advisor_id = str(current_user.id)
        
        rule_defs = await config_repo.get_applicable_rules(
            investor_id=investor_ctx.investor_id,
            advisor_id=advisor_id,
            segment=investor_ctx.segment,
            risk_category=investor_ctx.risk_category
        )
        db_scoring_settings = await config_repo.get_scoring_settings(advisor_id)
        db_severity_bands = await config_repo.get_severity_bands()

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

        resolved_configs = {}
        for r_def in rule_defs:
            resolved_configs[r_def.code] = ConfigResolver.resolve(
                rule_def=r_def,
                investor_ctx=investor_ctx,
                advisor_id=advisor_id
            )
            
        registry = get_all_rules()

        # Helper to run rules and score
        def _get_health(ctx):
            raw_findings = []
            for r_def in rule_defs:
                rule_class = registry.get(r_def.code)
                if not rule_class:
                    continue
                rule_instance = rule_class()
                findings = rule_instance.evaluate(context=ctx, investor=investor_ctx, config=resolved_configs[r_def.code])
                raw_findings.extend(findings)
                
            scored = Prioritiser.score_findings(raw_findings, resolved_configs, scoring_params, severity_bands)
            health_score, _ = HealthScoreCalculator.calculate(scored, severity_bands)
            return health_score
            
        health_before = _get_health(original_p_ctx)
        health_after = _get_health(mutated_p_ctx)
        
        # 5. Goal Probability Simulation (Monte Carlo)
        goal_orm = await goal_service.get_primary_goal(uuid.UUID(investor_ctx.investor_id))
        assumption_orm = await assumption_service.get_active_assumption_set()
        
        probability_before = None
        probability_after = None
        
        if goal_orm and assumption_orm:
            goal_ctx = GoalService.to_goal_context(goal_orm, original_p_ctx.as_of_date)
            assumptions = AssumptionService.to_capital_market_assumptions(assumption_orm)
            
            sector_config = resolved_configs.get("SECTOR_CONCENTRATION")
            single_config = resolved_configs.get("SINGLE_STOCK_CONCENTRATION")
            max_sector_pct = Decimal(str((sector_config.params.get("max_sector_pct") if sector_config else None) or 100))
            max_single_pct = Decimal(str((single_config.params.get("max_single_instrument_pct") if single_config else None) or 100))
            
            run_fingerprint = "simulation_temp"
            seed = derive_seed(original_p_ctx.snapshot_id, run_fingerprint)
            contributions = [goal_ctx.annual_contribution] * goal_ctx.horizon_years
            
            try:
                # Before
                process_before = WealthProcess.from_portfolio(original_p_ctx, assumptions, max_sector_pct, max_single_pct)
                proj_before = project_monte_carlo(
                    process=process_before,
                    initial_wealth=original_p_ctx.total_current_value,
                    contributions=contributions,
                    target_amount=goal_ctx.target_amount,
                    seed=seed
                )
                probability_before = proj_before.probability
                
                # After
                process_after = WealthProcess.from_portfolio(mutated_p_ctx, assumptions, max_sector_pct, max_single_pct)
                proj_after = project_monte_carlo(
                    process=process_after,
                    initial_wealth=mutated_p_ctx.total_current_value,
                    contributions=contributions,
                    target_amount=goal_ctx.target_amount,
                    seed=seed
                )
                probability_after = proj_after.probability
            except Exception as e:
                # Ignore unknown asset classes in simulation
                print(f"Simulation warning: {str(e)}")
                pass
        
        return SimulationResponse(
            portfolio_id=data.portfolio_id,
            health_score_before=health_before,
            health_score_after=health_after,
            health_delta=health_after - health_before,
            probability_before=float(probability_before) if probability_before is not None else None,
            probability_after=float(probability_after) if probability_after is not None else None,
        )
