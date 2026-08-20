"""
Verification of the demo dataset (TICKET-5).

WHY THESE TESTS EXIST
---------------------
The seed SCRIPTS write to Postgres and cannot be verified without a database.
The seed DATA can be - and it is the part that decides whether the demo works.
These tests import the same `seeds/demo_data.py` the writers use, push each
portfolio through the real engine, and assert the mandated scenarios fire to the
rupee (Readme S14).

If one of these fails, the demo is wrong on stage. That is the point.
"""

from datetime import date
from decimal import Decimal
from typing import Dict, List

import pytest

import app.engine.rules  # noqa: F401  - triggers rule registration
from app.engine.contracts import (
    HoldingContext,
    InvestorContext,
    PortfolioContext,
    ResolvedConfig,
    RuleFinding,
)
from app.engine.metrics.aggregator import MetricsAggregator
from app.engine.rules.registry import get_all_rules
from app.engine.scenario.assumptions import default_assumptions
from app.engine.scenario.process import WealthProcess
from app.engine.scenario.projection import project_analytic
from app.engine.scoring.prioritiser import Prioritiser, ScoringParams, SeverityBandDef
from seeds import demo_data as dd


# =====================================================================
# Shared builders
# =====================================================================

def build_context(investor: dict) -> PortfolioContext:
    """Turn a seeded investor into the context the engine sees."""
    rows = dd.holding_rows(investor)
    holdings = [
        HoldingContext(
            holding_id=f"h{index}",
            instrument_id=row["instrument_code"],
            instrument_name=row["instrument"]["name"],
            asset_class=row["instrument"]["asset_class"],
            sector=row["instrument"]["sector"],
            current_value=row["current_value"],
            invested_value=row["invested_value"],
            weight_pct=row["weight_pct"],
        )
        for index, row in enumerate(rows)
    ]
    total = dd.portfolio_total(investor)
    context = PortfolioContext(
        portfolio_id=f"p-{investor['client_code']}",
        snapshot_id=f"s-{investor['client_code']}",
        as_of_date=dd.AS_OF_DATE,
        total_current_value=total,
        total_invested_value=total,
        cash_balance=dd.cash_balance(investor),
        holdings=holdings,
    )
    MetricsAggregator.calculate_aggregates(context)
    return context


def run_rules(investor: dict) -> List[RuleFinding]:
    """Every seeded rule, with the params that investor's risk category resolves to."""
    context = build_context(investor)
    investor_ctx = InvestorContext(
        investor_id=investor["client_code"],
        risk_category=investor["risk_category"],
        segment=investor["segment"],
        age_band=investor["age_band"],
    )

    findings: List[RuleFinding] = []
    configs: Dict[str, ResolvedConfig] = {}

    for code, rule_class in get_all_rules().items():
        config = ResolvedConfig(
            rule_code=code,
            params=dd.resolved_params(investor["risk_category"], code),
            priority_weight=7,
            min_opportunity_amount=dd.MIN_OPPORTUNITY_AMOUNT,
            config_fingerprint="seed-fingerprint",
            source_scope=f"risk_category:{investor['risk_category']}",
        )
        configs[code] = config
        findings.extend(rule_class().evaluate(context, investor_ctx, config))

    scoring = ScoringParams(
        weight_breach=dd.SCORING_SETTINGS["weight_breach"],
        weight_amount=dd.SCORING_SETTINGS["weight_amount"],
        weight_rule=dd.SCORING_SETTINGS["weight_rule"],
        amount_normalisation_cap=dd.SCORING_SETTINGS["amount_normalisation_cap"],
    )
    bands = [
        SeverityBandDef(b["name"], b["min_score"], b["max_score"],
                        b["health_deduction"], b["colour_token"])
        for b in dd.SEVERITY_BANDS
    ]

    # Score so min_opportunity_amount suppression applies, exactly as a real run.
    return [s.finding for s in Prioritiser.score_findings(findings, configs, scoring, bands)]


def finding_for(investor: dict, rule_code: str, dimension_value: str) -> RuleFinding:
    matches = [
        f for f in run_rules(investor)
        if f.rule_code == rule_code and f.dimension_value == dimension_value
    ]
    assert matches, f"{rule_code} did not fire on {dimension_value} for {investor['client_code']}"
    return matches[0]


# =====================================================================
# 1. The mandated demo scenarios (Readme S14) - to the rupee
# =====================================================================

def test_scenario_1_sector_concentration():
    """42% financials vs a 30% limit on Rs.20L -> Rs.2,40,000 excess."""
    investor = dd.DEMO_INVESTORS_BY_CODE["DEMO-MOD-01"]
    context = build_context(investor)

    assert dd.portfolio_total(investor) == Decimal("2000000")
    assert context.weights_by_sector["Financial Services"] == Decimal("42.0000")

    finding = finding_for(investor, "SECTOR_CONCENTRATION", "Financial Services")
    assert finding.affected_amount == Decimal("240000.00")
    assert finding.threshold_value == Decimal("30")


def test_scenario_2_idle_cash():
    """Rs.4.2L cash vs a Rs.2L reserve -> Rs.2,20,000 deployable."""
    investor = dd.DEMO_INVESTORS_BY_CODE["DEMO-MOD-02"]

    assert dd.cash_balance(investor) == Decimal("420000")
    finding = finding_for(investor, "IDLE_CASH", "cash")
    assert finding.affected_amount == Decimal("220000.00")
    assert finding.observed_value == Decimal("420000.00")


def test_scenario_3_allocation_mismatch():
    """Conservative investor at 68% equity vs a 20-35% band -> Rs.6,60,000."""
    investor = dd.DEMO_INVESTORS_BY_CODE["DEMO-CONS-01"]
    context = build_context(investor)

    assert context.weights_by_asset_class["equity"] == Decimal("68.0000")
    finding = finding_for(investor, "ASSET_ALLOCATION_MISMATCH", "equity")
    assert finding.affected_amount == Decimal("660000.00")
    assert finding.threshold_value == Decimal("35")


def test_scenario_4_single_holding():
    """One holding at 31% vs a 15% limit on Rs.20L -> Rs.3,20,000."""
    investor = dd.DEMO_INVESTORS_BY_CODE["DEMO-MOD-03"]
    finding = finding_for(investor, "SINGLE_STOCK_CONCENTRATION", "Reliance Industries Ltd")

    assert finding.observed_value == Decimal("31.0000")
    assert finding.affected_amount == Decimal("320000.00")


def test_scenario_4_sector_excess_is_suppressed_not_hidden():
    """
    Reliance at 31% also puts Energy 1pp over its 30% limit - but that is only
    Rs.20,000, below min_opportunity_amount, so it is suppressed (Readme S17).
    That is what keeps Scenario 4 a single clean card.
    """
    investor = dd.DEMO_INVESTORS_BY_CODE["DEMO-MOD-03"]
    codes = {f.rule_code for f in run_rules(investor)}
    assert "SECTOR_CONCENTRATION" not in codes


def test_scenario_5_threshold_change_resolves_the_sector_finding():
    """
    Scenario 5 is an admin action, not seed data - but the seeded portfolio must
    respond to it. Raising the sector limit 30 -> 40 leaves 42% still breaching
    (Rs.40,000), and 45 resolves it entirely.
    """
    investor = dd.DEMO_INVESTORS_BY_CODE["DEMO-MOD-01"]
    context = build_context(investor)
    investor_ctx = InvestorContext(investor["client_code"], investor["risk_category"],
                                   investor["segment"])
    rule = get_all_rules()["SECTOR_CONCENTRATION"]()

    def fire(threshold):
        config = ResolvedConfig("SECTOR_CONCENTRATION", {"max_sector_pct": Decimal(threshold)},
                                7, dd.MIN_OPPORTUNITY_AMOUNT, "fp", "risk_category:moderate")
        return rule.evaluate(context, investor_ctx, config)

    assert fire("30")[0].affected_amount == Decimal("240000.00")
    assert fire("40")[0].affected_amount == Decimal("40000.00")
    assert fire("45") == []


# =====================================================================
# 2. Every investor behaves as documented
# =====================================================================

@pytest.mark.parametrize("investor", dd.DEMO_INVESTORS, ids=lambda i: i["client_code"])
def test_investor_fires_exactly_the_documented_rules(investor):
    """
    Each seeded investor declares `expected_rules`. Drift between the data and
    that declaration is how a demo quietly stops matching its own script.
    """
    fired = sorted({f.rule_code for f in run_rules(investor)})
    assert fired == sorted(set(investor["expected_rules"])), (
        f"{investor['client_code']} ({investor['scenario']}) fired {fired}"
    )


@pytest.mark.parametrize("investor", dd.DEMO_INVESTORS, ids=lambda i: i["client_code"])
def test_weights_sum_to_100(investor):
    context = build_context(investor)
    total = sum(context.weights_by_asset_class.values(), Decimal("0"))
    assert abs(total - Decimal("100")) <= Decimal("0.01")


@pytest.mark.parametrize("investor", dd.DEMO_INVESTORS, ids=lambda i: i["client_code"])
def test_cash_balance_matches_cash_holdings(investor):
    """cash_balance is DERIVED from cash holdings, never additional to them."""
    context = build_context(investor)
    from_holdings = sum(
        (h.current_value for h in context.holdings if h.asset_class == "cash"),
        Decimal("0"),
    )
    assert context.cash_balance == from_holdings


# =====================================================================
# 3. Determinism
# =====================================================================

def test_holding_rows_are_deterministic():
    """A reseed must reproduce identical numbers - no randomness, no clock."""
    investor = dd.DEMO_INVESTORS_BY_CODE["DEMO-MOD-01"]
    first = dd.holding_rows(investor)
    second = dd.holding_rows(investor)

    assert [(r["instrument_code"], r["current_value"], r["invested_value"], r["weight_pct"])
            for r in first] == \
           [(r["instrument_code"], r["current_value"], r["invested_value"], r["weight_pct"])
            for r in second]


def test_findings_are_deterministic():
    investor = dd.DEMO_INVESTORS_BY_CODE["DEMO-CONS-01"]
    first = [(f.rule_code, f.dimension_value, f.affected_amount) for f in run_rules(investor)]
    second = [(f.rule_code, f.dimension_value, f.affected_amount) for f in run_rules(investor)]
    assert first == second


# =====================================================================
# 4. Referential integrity of the seed data
# =====================================================================

def test_every_holding_references_a_known_instrument():
    for investor in dd.DEMO_INVESTORS:
        for code, _ in investor["holdings"]:
            assert code in dd.INSTRUMENTS_BY_CODE, (
                f"{investor['client_code']} references unknown instrument {code}"
            )


def test_instrument_codes_are_unique():
    codes = [i["code"] for i in dd.INSTRUMENTS]
    assert len(codes) == len(set(codes))


def test_client_codes_are_unique():
    codes = [i["client_code"] for i in dd.DEMO_INVESTORS]
    assert len(codes) == len(set(codes))


def test_rule_configs_cover_every_rule_and_risk_category():
    configs = dd.rule_configs()
    seeded = {(c["rule_code"], c["scope_ref_key"]) for c in configs}
    expected = {
        (definition["code"], risk)
        for definition in dd.RULE_DEFINITIONS
        for risk in (dd.RISK_CONSERVATIVE, dd.RISK_MODERATE, dd.RISK_AGGRESSIVE)
    }
    assert seeded == expected


def test_only_implemented_rules_are_seeded():
    """
    A definition without a registered plugin appears in the admin catalogue and
    then silently never fires - analysis_service skips unknown codes.
    """
    seeded = {d["code"] for d in dd.RULE_DEFINITIONS}
    implemented = set(get_all_rules().keys())
    assert seeded == implemented


def test_assumptions_cover_every_asset_class_in_use():
    """A missing asset class raises UnknownAssetClassError at projection time."""
    priced = {e["asset_class"] for e in dd.ASSUMPTION_SET["entries"]}
    used = {
        instrument["asset_class"]
        for investor in dd.DEMO_INVESTORS
        for code, _ in investor["holdings"]
        for instrument in [dd.INSTRUMENTS_BY_CODE[code]]
    }
    assert used <= priced, f"no assumption for: {sorted(used - priced)}"


def test_model_allocations_are_internally_consistent():
    for risk, bands in dd.MODEL_ALLOCATIONS.items():
        targets = sum((b["target_pct"] for b in bands.values()), Decimal("0"))
        assert targets == Decimal("100"), f"{risk} targets sum to {targets}"
        for asset_class, band in bands.items():
            assert band["min_pct"] <= band["target_pct"] <= band["max_pct"], (
                f"{risk}/{asset_class} band is inconsistent"
            )


# =====================================================================
# 5. Goals - enough variety for the ranking to mean something
# =====================================================================

@pytest.mark.parametrize("investor", dd.DEMO_INVESTORS, ids=lambda i: i["client_code"])
def test_every_investor_has_a_usable_goal(investor):
    goal = investor["goal"]
    assert goal["target_date"] > date.today(), "target_date must be in the future"
    assert Decimal(goal["target_amount"]) > 0
    assert Decimal(goal["annual_contribution"]) >= 0
    assert goal["priority"] == 1


def test_goal_horizons_and_types_vary():
    horizons = {i["goal"]["target_date"].year for i in dd.DEMO_INVESTORS}
    types = {i["goal"]["goal_type"] for i in dd.DEMO_INVESTORS}
    assert len(horizons) >= 6, "too few distinct horizons for ranking to be non-trivial"
    assert len(types) >= 3


def test_goal_probabilities_spread_across_the_book():
    """
    The ranking is only meaningful if the book's odds actually differ. A spread
    under ~40 points would make the queue arbitrary.
    """
    assumptions = default_assumptions()
    probabilities = []

    for investor in dd.DEMO_INVESTORS:
        context = build_context(investor)
        goal = investor["goal"]
        horizon = max(0, round((goal["target_date"] - date.today()).days / 365.25))
        process = WealthProcess.from_portfolio(
            context, assumptions,
            Decimal(str(dd.resolved_params(investor["risk_category"],
                                           "SECTOR_CONCENTRATION")["max_sector_pct"])),
            Decimal(str(dd.resolved_params(investor["risk_category"],
                                           "SINGLE_STOCK_CONCENTRATION")["max_single_instrument_pct"])),
        )
        projection = project_analytic(
            process,
            context.total_current_value,
            [Decimal(goal["annual_contribution"])] * horizon,
            Decimal(goal["target_amount"]),
        )
        probabilities.append(projection.probability)

    spread = max(probabilities) - min(probabilities)
    assert spread > Decimal("0.4"), f"goal probabilities only span {spread}"


def test_clean_portfolios_still_differ_on_goal_odds():
    """
    The epic's whole case in one assertion: investors who breach NOTHING - and
    are therefore invisible to severity ranking - still have materially
    different goal probabilities.
    """
    clean = [i for i in dd.DEMO_INVESTORS if not i["expected_rules"]]
    assert len(clean) >= 3

    assumptions = default_assumptions()
    probabilities = []
    for investor in clean:
        context = build_context(investor)
        goal = investor["goal"]
        horizon = max(0, round((goal["target_date"] - date.today()).days / 365.25))
        process = WealthProcess.from_portfolio(context, assumptions, Decimal("100"), Decimal("100"))
        probabilities.append(
            project_analytic(
                process, context.total_current_value,
                [Decimal(goal["annual_contribution"])] * horizon,
                Decimal(goal["target_amount"]),
            ).probability
        )

    assert max(probabilities) - min(probabilities) > Decimal("0.3"), (
        "clean portfolios have near-identical odds; they would not demonstrate "
        "the gap between severity ranking and goal ranking"
    )
