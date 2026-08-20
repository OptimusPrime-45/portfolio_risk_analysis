import uuid
from datetime import date
from decimal import Decimal
import pytest

from app.engine.contracts import (
    ContributingHolding,
    DimensionType,
    HoldingContext,
    InsightType,
    InvestorContext,
    PortfolioContext,
    ResolvedConfig,
    ThresholdOperator,
)
from app.engine.metrics.aggregator import MetricsAggregator
from app.engine.config_resolver import ConfigResolver
from app.engine.rules.sector_concentration import SectorConcentrationRule
from app.engine.scoring.prioritiser import Prioritiser, ScoringParams, SeverityBandDef
from app.engine.scoring.health_score import HealthScoreCalculator
from app.models.config import RuleDefinition, RuleConfig


# =====================================================================
# 1. Metrics Aggregator Tests
# =====================================================================

def test_aggregator_standard_portfolio():
    holdings = [
        HoldingContext(
            holding_id="h1", instrument_id="i1", instrument_name="HDFC Bank",
            asset_class="equity", sector="Financial Services",
            current_value=Decimal("420000"), invested_value=Decimal("350000"),
            weight_pct=Decimal("21.0000")
        ),
        HoldingContext(
            holding_id="h2", instrument_id="i2", instrument_name="ICICI Bank",
            asset_class="equity", sector="Financial Services",
            current_value=Decimal("260000"), invested_value=Decimal("220000"),
            weight_pct=Decimal("13.0000")
        ),
        HoldingContext(
            holding_id="h3", instrument_id="i3", instrument_name="SBI Cards",
            asset_class="equity", sector="Financial Services",
            current_value=Decimal("160000"), invested_value=Decimal("150000"),
            weight_pct=Decimal("8.0000")
        ),
        HoldingContext(
            holding_id="h4", instrument_id="i4", instrument_name="TCS",
            asset_class="equity", sector="Technology",
            current_value=Decimal("300000"), invested_value=Decimal("250000"),
            weight_pct=Decimal("15.0000")
        ),
        HoldingContext(
            holding_id="h5", instrument_id="i5", instrument_name="Govt Bond",
            asset_class="debt", sector=None,
            current_value=Decimal("860000"), invested_value=Decimal("860000"),
            weight_pct=Decimal("43.0000")
        ),
    ]

    ctx = PortfolioContext(
        portfolio_id="p1",
        snapshot_id="s1",
        as_of_date=date(2026, 8, 20),
        total_current_value=Decimal("2000000"), # ₹20 Lakhs
        total_invested_value=Decimal("1830000"),
        cash_balance=Decimal("0"),
        holdings=holdings
    )

    MetricsAggregator.calculate_aggregates(ctx)

    # Asset class weights: Equity = 11.4L / 20L = 57%, Debt = 8.6L / 20L = 43%
    assert ctx.weights_by_asset_class["equity"] == Decimal("57.0000")
    assert ctx.weights_by_asset_class["debt"] == Decimal("43.0000")

    # Sector weights: Financial Services = 8.4L / 20L = 42%, Technology = 3L / 20L = 15%
    assert ctx.weights_by_sector["Financial Services"] == Decimal("42.0000")
    assert ctx.weights_by_sector["Technology"] == Decimal("15.0000")


def test_aggregator_zero_value_edge_case():
    ctx = PortfolioContext(
        portfolio_id="p1",
        snapshot_id="s1",
        as_of_date=date(2026, 8, 20),
        total_current_value=Decimal("0"),
        total_invested_value=Decimal("0"),
        cash_balance=Decimal("0"),
        holdings=[]
    )
    MetricsAggregator.calculate_aggregates(ctx)
    assert ctx.weights_by_asset_class == {}
    assert ctx.weights_by_sector == {}


# =====================================================================
# 2. Config Resolver Tests
# =====================================================================

def test_config_resolver_precedence_and_types():
    rule_def = RuleDefinition(
        id=uuid.uuid4(),
        code="SECTOR_CONCENTRATION",
        name="Sector Concentration",
        insight_type="risk",
        dimension="sector",
        default_params_json={"max_sector_pct": 30.0, "is_active_flag": True},
        param_schema_json={},
        explanation_template="test",
        action_template="test",
        default_priority_weight=5,
        is_active=True
    )

    # 1. Global config: max_sector_pct = 35.0
    cfg_global = RuleConfig(
        id=uuid.uuid4(),
        rule_definition_id=rule_def.id,
        scope_type="global",
        params_json={"max_sector_pct": 35.0},
        priority_weight=6,
        is_enabled=True
    )

    # 2. Risk category config: moderate -> max_sector_pct = 30.0
    cfg_risk = RuleConfig(
        id=uuid.uuid4(),
        rule_definition_id=rule_def.id,
        scope_type="risk_category",
        scope_ref_key="moderate",
        params_json={"max_sector_pct": 30.0},
        priority_weight=7,
        is_enabled=True
    )

    rule_def.configs = [cfg_global, cfg_risk]

    investor = InvestorContext(
        investor_id="inv1",
        risk_category="moderate",
        segment="affluent"
    )

    resolved = ConfigResolver.resolve(
        rule_def=rule_def,
        investor_ctx=investor,
        advisor_id="adv1"
    )

    assert resolved.params["max_sector_pct"] == Decimal("30.0")
    assert resolved.params["is_active_flag"] is True  # Boolean preserved without crash
    assert resolved.priority_weight == 7
    assert resolved.source_scope == "risk_category:moderate"
    assert resolved.rule_config_id == str(cfg_risk.id)
    assert len(resolved.config_fingerprint) == 64


# =====================================================================
# 3. Sector Concentration Rule & Demo Scenario 1 Tests
# =====================================================================

def test_sector_concentration_scenario_1():
    """
    Scenario 1 from Readme:
    Investor MODERATE-01, ₹20L portfolio, ₹8.4L in financial services (42%).
    Threshold is 30%.
    Excess pp: 12.0 pp
    Affected amount: ₹2,40,000
    Contributing holdings: HDFC Bank, ICICI Bank, SBI Cards
    """
    holdings = [
        HoldingContext(
            holding_id="h1", instrument_id="i1", instrument_name="HDFC Bank",
            asset_class="equity", sector="Financial Services",
            current_value=Decimal("420000"), invested_value=Decimal("350000"),
            weight_pct=Decimal("21.0000")
        ),
        HoldingContext(
            holding_id="h2", instrument_id="i2", instrument_name="ICICI Bank",
            asset_class="equity", sector="Financial Services",
            current_value=Decimal("260000"), invested_value=Decimal("220000"),
            weight_pct=Decimal("13.0000")
        ),
        HoldingContext(
            holding_id="h3", instrument_id="i3", instrument_name="SBI Cards",
            asset_class="equity", sector="Financial Services",
            current_value=Decimal("160000"), invested_value=Decimal("150000"),
            weight_pct=Decimal("8.0000")
        ),
    ]

    ctx = PortfolioContext(
        portfolio_id="p1",
        snapshot_id="s1",
        as_of_date=date(2026, 8, 20),
        total_current_value=Decimal("2000000"),
        total_invested_value=Decimal("1830000"),
        cash_balance=Decimal("0"),
        holdings=holdings,
        weights_by_sector={"Financial Services": Decimal("42.0000")}
    )

    investor = InvestorContext(
        investor_id="inv1",
        risk_category="moderate",
        segment="affluent"
    )

    config = ResolvedConfig(
        rule_code="SECTOR_CONCENTRATION",
        params={"max_sector_pct": Decimal("30.0")},
        priority_weight=7,
        source_scope="risk_category:moderate"
    )

    rule = SectorConcentrationRule()
    findings = rule.evaluate(context=ctx, investor=investor, config=config)

    assert len(findings) == 1
    f = findings[0]

    assert f.rule_code == "SECTOR_CONCENTRATION"
    assert f.dimension == DimensionType.SECTOR
    assert f.dimension_value == "Financial Services"
    assert f.observed_value == Decimal("42.0000")
    assert f.threshold_value == Decimal("30.0")
    assert f.breach_magnitude == Decimal("12.0000")
    assert f.affected_amount == Decimal("240000.00") # Exactly ₹2.4 Lakhs
    assert len(f.contributing_holdings) == 3
    assert f.contributing_holdings[0].name == "HDFC Bank"
    assert f.contributing_holdings[0].value == Decimal("420000")


def test_sector_concentration_missing_param_guardrail():
    rule = SectorConcentrationRule()
    ctx = PortfolioContext(
        portfolio_id="p1", snapshot_id="s1", as_of_date=date(2026, 8, 20),
        total_current_value=Decimal("1000000"), total_invested_value=Decimal("1000000"),
        cash_balance=Decimal("0"), holdings=[]
    )
    investor = InvestorContext(investor_id="inv1", risk_category="moderate", segment="mass")
    config = ResolvedConfig(rule_code="SECTOR_CONCENTRATION", params={}, priority_weight=5)

    with pytest.raises(ValueError, match="requires parameter 'max_sector_pct'"):
        rule.evaluate(context=ctx, investor=investor, config=config)


# =====================================================================
# 4. Scoring & Prioritisation Tests
# =====================================================================

def test_prioritiser_and_health_score():
    finding = SectorConcentrationRule().evaluate(
        context=PortfolioContext(
            portfolio_id="p1", snapshot_id="s1", as_of_date=date(2026, 8, 20),
            total_current_value=Decimal("2000000"), total_invested_value=Decimal("1830000"),
            cash_balance=Decimal("0"), holdings=[],
            weights_by_sector={"Financial Services": Decimal("42.0000")}
        ),
        investor=InvestorContext(investor_id="inv1", risk_category="moderate", segment="affluent"),
        config=ResolvedConfig(
            rule_code="SECTOR_CONCENTRATION",
            params={"max_sector_pct": Decimal("30.0")},
            priority_weight=7
        )
    )[0]

    configs = {
        "SECTOR_CONCENTRATION": ResolvedConfig(
            rule_code="SECTOR_CONCENTRATION",
            params={"max_sector_pct": Decimal("30.0")},
            priority_weight=7,
            min_opportunity_amount=Decimal("25000")
        )
    }

    params = ScoringParams(
        weight_breach=Decimal("0.40"),
        weight_amount=Decimal("0.40"),
        weight_rule=Decimal("0.20"),
        amount_normalisation_cap=Decimal("1000000")
    )

    bands = [
        SeverityBandDef(name="critical", min_score=Decimal("80"), max_score=Decimal("100"), health_deduction=Decimal("25"), colour_token="red"),
        SeverityBandDef(name="high", min_score=Decimal("60"), max_score=Decimal("79.99"), health_deduction=Decimal("15"), colour_token="orange"),
        SeverityBandDef(name="medium", min_score=Decimal("35"), max_score=Decimal("59.99"), health_deduction=Decimal("8"), colour_token="amber"),
        SeverityBandDef(name="low", min_score=Decimal("0"), max_score=Decimal("34.99"), health_deduction=Decimal("3"), colour_token="slate"),
    ]

    scored = Prioritiser.score_findings(
        findings=[finding],
        configs=configs,
        params=params,
        bands=bands
    )

    assert len(scored) == 1
    sf = scored[0]
    # breach_norm = (42 - 30) / 30 = 0.40
    # amount_norm = 240000 / 1000000 = 0.24
    # rule_norm = 7 / 10 = 0.70
    # score = 100 * (0.40*0.40 + 0.40*0.24 + 0.20*0.70) = 100 * (0.16 + 0.096 + 0.14) = 39.60
    assert sf.priority_score == Decimal("39.60")
    assert sf.severity == "medium"

    # Health score deduction
    health, breakdown = HealthScoreCalculator.calculate(
        scored_findings=scored,
        bands=bands
    )
    # 100 - 8 = 92
    assert health == Decimal("92.00")
    assert len(breakdown) == 1
    assert breakdown[0]["rule_code"] == "SECTOR_CONCENTRATION"
    assert breakdown[0]["deduction"] == 8.0


def test_health_score_opportunity_does_not_deduct():
    """Verify that OPPORTUNITY insights do NOT penalize portfolio health."""
    opp_finding = SectorConcentrationRule().evaluate(
        context=PortfolioContext(
            portfolio_id="p1", snapshot_id="s1", as_of_date=date(2026, 8, 20),
            total_current_value=Decimal("2000000"), total_invested_value=Decimal("1830000"),
            cash_balance=Decimal("400000"), holdings=[],
            weights_by_sector={}
        ),
        investor=InvestorContext(investor_id="inv1", risk_category="moderate", segment="affluent"),
        config=ResolvedConfig(rule_code="SECTOR_CONCENTRATION", params={"max_sector_pct": Decimal("30.0")}, priority_weight=5)
    )

    from app.engine.scoring.prioritiser import ScoredFinding
    # Create a simulated high severity opportunity finding (e.g. Idle cash)
    fake_opp = ScoredFinding(
        finding=ContributingHolding(holding_id="h1", name="cash", value=Decimal("400000"), weight_pct=Decimal("20")),
        priority_score=Decimal("75.00"),
        severity="high"
    )
    # Replace finding with an actual Finding marked as OPPORTUNITY
    from app.engine.contracts import RuleFinding
    fake_opp_finding = RuleFinding(
        rule_code="IDLE_CASH",
        insight_type=InsightType.OPPORTUNITY,
        dimension=DimensionType.CASH,
        dimension_value="Cash & Liquid",
        observed_value=Decimal("420000"),
        observed_unit="amount",
        threshold_value=Decimal("200000"),
        threshold_operator=ThresholdOperator.GREATER_THAN,
        breach_magnitude=Decimal("220000"),
        affected_amount=Decimal("220000"),
        contributing_holdings=[]
    )
    fake_opp.finding = fake_opp_finding

    bands = [
        SeverityBandDef(name="high", min_score=Decimal("60"), max_score=Decimal("79.99"), health_deduction=Decimal("15"), colour_token="orange")
    ]

    health, breakdown = HealthScoreCalculator.calculate(
        scored_findings=[fake_opp],
        bands=bands
    )

    # Should remain 100 because opportunities don't deduct
    assert health == Decimal("100.00")
    assert len(breakdown) == 0
