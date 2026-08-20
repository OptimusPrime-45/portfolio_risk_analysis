"""
Modelling spikes for TICKET-1. Run with `-s` - the NUMBERS are the deliverable.

    pytest tests/unit/test_scenario_spikes.py -s -q

Order matters: S2 -> S3 -> S1.
  S2 proves the two evaluation paths agree.
  S3 proves the concentration premium behaves.
  Only then is S1's divergence number meaningful - running S1 first risks a
  verdict driven by a bug in the premium rather than by real signal.

Every spike is deterministic: fixed seeds, no wall-clock, no unseeded randomness.
A flaky gate is worse than no gate.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Dict, List, Tuple

import pytest

from app.engine.contracts import (
    CapitalMarketAssumptions,
    ContributingHolding,
    DimensionType,
    HoldingContext,
    InsightType,
    PortfolioContext,
    ResolvedConfig,
    RuleFinding,
    ThresholdOperator,
)
from app.engine.metrics.aggregator import MetricsAggregator
from app.engine.scenario.assumptions import default_assumptions, scaled_assumptions
from app.engine.scenario.concentration import concentration_factor
from app.engine.scenario.process import WealthProcess
from app.engine.scenario.projection import project_analytic
from app.engine.scenario.seeding import derive_seed
from app.engine.scenario.simulator import project_monte_carlo
from app.engine.scoring.prioritiser import Prioritiser, ScoringParams, SeverityBandDef


# Readme S16 scoring defaults
SCORING = ScoringParams(
    weight_breach=Decimal("0.40"),
    weight_amount=Decimal("0.40"),
    weight_rule=Decimal("0.20"),
    amount_normalisation_cap=Decimal("1000000"),
)
BANDS: List[SeverityBandDef] = [
    SeverityBandDef("critical", Decimal("80"), Decimal("100"), Decimal("25"), "red"),
    SeverityBandDef("high", Decimal("60"), Decimal("79.99"), Decimal("15"), "orange"),
    SeverityBandDef("medium", Decimal("35"), Decimal("59.99"), Decimal("8"), "amber"),
    SeverityBandDef("low", Decimal("0"), Decimal("34.99"), Decimal("3"), "grey"),
]

MAX_SECTOR_PCT = Decimal("30")
MAX_SINGLE_PCT = Decimal("15")


# =====================================================================
# Synthetic book
# =====================================================================

@dataclass(frozen=True)
class Client:
    name: str
    value: Decimal            # portfolio value
    equity_pct: Decimal       # equity share, pp
    top_sector_pct: Decimal   # largest sector weight, pp
    top_single_pct: Decimal   # largest single equity weight, pp
    target: Decimal
    horizon: int
    contribution: Decimal


# 15 clients. Deliberately built so portfolio SIZE (which drives rupee breach
# amounts, and therefore severity) varies independently of goal pressure (which
# depends on target, horizon and contribution). If the two orderings agreed
# anyway, that would be real evidence severity is a sufficient proxy.
BOOK: Tuple[Client, ...] = (
    Client("Sharma, R.",  Decimal("8000000"), Decimal("62"), Decimal("42"), Decimal("21"), Decimal("30000000"), 22, Decimal("240000")),
    Client("Iyer, M.",    Decimal("2500000"), Decimal("70"), Decimal("38"), Decimal("19"), Decimal("9000000"),   6, Decimal("300000")),
    Client("Nair, P.",    Decimal("5200000"), Decimal("55"), Decimal("31"), Decimal("16"), Decimal("18000000"), 18, Decimal("180000")),
    Client("Kapoor, A.",  Decimal("12000000"), Decimal("48"), Decimal("29"), Decimal("14"), Decimal("40000000"), 20, Decimal("500000")),
    Client("Reddy, S.",   Decimal("1800000"), Decimal("75"), Decimal("52"), Decimal("33"), Decimal("6000000"),   9, Decimal("120000")),
    Client("Bose, T.",    Decimal("9500000"), Decimal("40"), Decimal("26"), Decimal("11"), Decimal("22000000"), 15, Decimal("200000")),
    Client("Menon, K.",   Decimal("3100000"), Decimal("68"), Decimal("45"), Decimal("27"), Decimal("14000000"),  8, Decimal("150000")),
    Client("Gupta, V.",   Decimal("15000000"), Decimal("35"), Decimal("22"), Decimal("9"),  Decimal("35000000"), 25, Decimal("300000")),
    Client("Rao, L.",     Decimal("4400000"), Decimal("60"), Decimal("36"), Decimal("18"), Decimal("11000000"), 12, Decimal("100000")),
    Client("Shah, D.",    Decimal("2200000"), Decimal("80"), Decimal("48"), Decimal("30"), Decimal("20000000"),  7, Decimal("240000")),
    Client("Verma, N.",   Decimal("6700000"), Decimal("52"), Decimal("28"), Decimal("13"), Decimal("16000000"), 16, Decimal("220000")),
    Client("Joshi, H.",   Decimal("1200000"), Decimal("72"), Decimal("40"), Decimal("24"), Decimal("5000000"),  11, Decimal("60000")),
    Client("Pillai, G.",  Decimal("10500000"), Decimal("45"), Decimal("33"), Decimal("17"), Decimal("26000000"), 14, Decimal("400000")),
    Client("Das, B.",     Decimal("3600000"), Decimal("65"), Decimal("35"), Decimal("20"), Decimal("13000000"), 10, Decimal("140000")),
    Client("Khan, F.",    Decimal("7300000"), Decimal("58"), Decimal("30"), Decimal("15"), Decimal("19000000"), 19, Decimal("260000")),
)


def build_portfolio(c: Client) -> PortfolioContext:
    """
    Construct a normalised portfolio matching the client's exposure profile.

    Equity is split into: the dominant single holding, the rest of its sector,
    and a diversified remainder. Debt is one holding.
    """
    total = c.value
    equity_val = total * c.equity_pct / Decimal("100")
    debt_val = total - equity_val

    single_val = total * c.top_single_pct / Decimal("100")
    sector_rest_val = total * (c.top_sector_pct - c.top_single_pct) / Decimal("100")
    other_equity_val = equity_val - single_val - sector_rest_val

    def pct(v: Decimal) -> str:
        return str((v / total * Decimal("100")).quantize(Decimal("0.0001")))

    holdings = [
        HoldingContext("h1", "i1", "Top Holding", "equity", "Financial Services",
                       single_val, single_val, Decimal(pct(single_val))),
        HoldingContext("h2", "i2", "Sector Peer", "equity", "Financial Services",
                       sector_rest_val, sector_rest_val, Decimal(pct(sector_rest_val))),
        HoldingContext("h3", "i3", "Diversified Equity", "equity", "Technology",
                       other_equity_val, other_equity_val, Decimal(pct(other_equity_val))),
        HoldingContext("h4", "i4", "Debt Fund", "debt", None,
                       debt_val, debt_val, Decimal(pct(debt_val))),
    ]

    ctx = PortfolioContext(
        portfolio_id=f"p-{c.name}",
        snapshot_id=f"s-{c.name}",
        as_of_date=date(2026, 8, 21),
        total_current_value=total,
        total_invested_value=total,
        cash_balance=Decimal("0"),
        holdings=holdings,
    )
    MetricsAggregator.calculate_aggregates(ctx)
    return ctx


def goal_probability(c: Client, assumptions: CapitalMarketAssumptions) -> Decimal:
    ctx = build_portfolio(c)
    process = WealthProcess.from_portfolio(ctx, assumptions, MAX_SECTOR_PCT, MAX_SINGLE_PCT)
    return project_analytic(
        process, c.value, [c.contribution] * c.horizon, c.target
    ).probability


def severity_score(c: Client) -> Decimal:
    """
    Highest priority score across the client's findings, using the REAL
    Prioritiser - so S1 compares against production scoring, not a stand-in.
    """
    findings: List[RuleFinding] = []

    if c.top_sector_pct > MAX_SECTOR_PCT:
        excess = (c.top_sector_pct - MAX_SECTOR_PCT) / Decimal("100") * c.value
        findings.append(RuleFinding(
            rule_code="SECTOR_CONCENTRATION",
            insight_type=InsightType.RISK,
            dimension=DimensionType.SECTOR,
            dimension_value="Financial Services",
            observed_value=c.top_sector_pct,
            observed_unit="pct",
            threshold_value=MAX_SECTOR_PCT,
            threshold_operator=ThresholdOperator.GREATER_THAN,
            breach_magnitude=c.top_sector_pct - MAX_SECTOR_PCT,
            affected_amount=excess,
            contributing_holdings=[
                ContributingHolding("h1", "Top Holding", c.value * c.top_single_pct / 100, c.top_single_pct)
            ],
        ))

    if c.top_single_pct > MAX_SINGLE_PCT:
        excess = (c.top_single_pct - MAX_SINGLE_PCT) / Decimal("100") * c.value
        findings.append(RuleFinding(
            rule_code="SINGLE_STOCK_CONCENTRATION",
            insight_type=InsightType.RISK,
            dimension=DimensionType.INSTRUMENT,
            dimension_value="Top Holding",
            observed_value=c.top_single_pct,
            observed_unit="pct",
            threshold_value=MAX_SINGLE_PCT,
            threshold_operator=ThresholdOperator.GREATER_THAN,
            breach_magnitude=c.top_single_pct - MAX_SINGLE_PCT,
            affected_amount=excess,
            contributing_holdings=[],
        ))

    if not findings:
        return Decimal("0")

    configs: Dict[str, ResolvedConfig] = {
        "SECTOR_CONCENTRATION": ResolvedConfig("SECTOR_CONCENTRATION", {}, 7, None, "fp", "global"),
        "SINGLE_STOCK_CONCENTRATION": ResolvedConfig("SINGLE_STOCK_CONCENTRATION", {}, 8, None, "fp", "global"),
    }
    scored = Prioritiser.score_findings(findings, configs, SCORING, BANDS)
    return max(s.priority_score for s in scored)


# =====================================================================
# S2 - do the analytic and Monte Carlo paths agree?
# =====================================================================

S2_TOLERANCE = 0.02


def test_s2_analytic_matches_monte_carlo():
    base = default_assumptions()
    rows = []
    worst = 0.0

    for horizon in (5, 10, 22, 30):
        for equity_vol in (Decimal("8"), Decimal("15"), Decimal("25")):
            for contribution in (Decimal("0"), Decimal("120000")):
                vols = dict(base.volatilities)
                vols["equity"] = equity_vol
                assumptions = CapitalMarketAssumptions(
                    assumption_set_id="s2", version=1,
                    expected_returns=dict(base.expected_returns),
                    volatilities=vols,
                    correlations=dict(base.correlations),
                    concentration_k=base.concentration_k,
                )
                process = WealthProcess.from_weights({"equity": 0.6, "debt": 0.4}, assumptions)

                w0 = Decimal("2000000")
                contrib = [contribution] * horizon
                target = Decimal("8000000")
                seed = derive_seed(f"s2-{horizon}-{equity_vol}", str(contribution))

                an = project_analytic(process, w0, contrib, target)
                mc = project_monte_carlo(process, w0, contrib, target, seed=seed, n_paths=100_000)

                err = abs(float(an.probability) - float(mc.probability))
                worst = max(worst, err)
                rows.append((horizon, equity_vol, contribution, an.probability, mc.probability, err))

    print("\n\n=== S2: analytic vs Monte Carlo ===")
    print(f"{'horizon':>8} {'eq vol':>7} {'contrib':>9} {'analytic':>9} {'MC':>9} {'abs err':>9}")
    for h, v, c, a, m, e in rows:
        print(f"{h:>8} {str(v):>7} {str(c):>9} {str(a):>9} {str(m):>9} {e:>9.4f}")
    print(f"\nworst absolute error: {worst:.4f}  (tolerance {S2_TOLERANCE}, "
          f"MC standard error at 100k paths ~= 0.0016)")
    print("VERDICT: analytic approximation is usable for book-wide ranking"
          if worst <= S2_TOLERANCE else "VERDICT: FAIL - drop analytic, run MC everywhere")

    assert worst <= S2_TOLERANCE, f"worst analytic/MC divergence {worst:.4f} exceeds {S2_TOLERANCE}"


# =====================================================================
# S3 - is the concentration premium sane, and is the ranking stable?
# =====================================================================

def test_s3_concentration_premium_sweep():
    """
    Sweep k and confirm the premium behaves for REACHABLE goals.

    Note the documented hazard: above the median outcome the effect reverses
    (see test_risk_seeking_crossover_above_the_median). The sweep therefore
    tests targets set at 80% of the median - clients who are on track, which is
    where de-concentration is supposed to help.
    """
    base = default_assumptions()
    weights = {"equity": 0.6, "debt": 0.4}
    w0, contrib = Decimal("2000000"), [Decimal("200000")] * 15

    print("\n\n=== S3a: concentration premium sweep ===")
    print(f"{'k':>6} {'sigma clean':>12} {'sigma conc':>11} {'P clean':>9} {'P conc':>9} {'delta-P':>9}")

    clean_proc = WealthProcess.from_weights(weights, base, Decimal("0"))
    median = project_analytic(clean_proc, w0, contrib, Decimal("1")).median
    target = (median * Decimal("0.8")).quantize(Decimal("1"))

    for k in (Decimal("0.1"), Decimal("0.25"), Decimal("0.5"), Decimal("0.75"), Decimal("1.0")):
        assumptions = CapitalMarketAssumptions(
            assumption_set_id="s3", version=1,
            expected_returns=dict(base.expected_returns),
            volatilities=dict(base.volatilities),
            correlations=dict(base.correlations),
            concentration_k=k,
        )
        clean = WealthProcess.from_weights(weights, assumptions, Decimal("0"))
        conc = WealthProcess.from_weights(weights, assumptions, Decimal("0.4"))

        p_clean = project_analytic(clean, w0, contrib, target).probability
        p_conc = project_analytic(conc, w0, contrib, target).probability
        delta = p_clean - p_conc

        print(f"{str(k):>6} {clean.sigma_adj:>12.4f} {conc.sigma_adj:>11.4f} "
              f"{str(p_clean):>9} {str(p_conc):>9} {str(delta):>9}")

        assert delta > Decimal("0"), f"de-concentration failed to help at k={k}"

    print(f"\ntarget = {target} (80% of median {median})")
    print("VERDICT: premium ordering is sane for reachable goals; k is a free "
          "parameter scaling effect size, not sign")


def test_s3_ranking_stability_under_assumption_sweep():
    """
    Re-rank the whole book under low / base / high equity return assumptions and
    report top-5 membership stability.

    PRD open question Q2: if the top of the queue churns under plausible
    assumptions, the honest output is an at-risk SET with bands, not a ranked
    list - and that changes TICKET-7 and TICKET-9.
    """
    base = default_assumptions()
    scenarios = {
        "low  (equity 8%)": scaled_assumptions(base, Decimal("8.0"), version=2),
        "base (equity 11%)": base,
        "high (equity 14%)": scaled_assumptions(base, Decimal("14.0"), version=3),
    }

    rankings: Dict[str, List[str]] = {}
    print("\n\n=== S3b: ranking stability under assumption sweep ===")

    for label, assumptions in scenarios.items():
        scored = [(c.name, goal_probability(c, assumptions)) for c in BOOK]
        scored.sort(key=lambda x: x[1])          # most at risk first
        rankings[label] = [name for name, _ in scored]
        top5 = ", ".join(f"{n} ({p})" for n, p in scored[:5])
        print(f"{label:>18}: {top5}")

    sets = [set(r[:5]) for r in rankings.values()]
    common = set.intersection(*sets)
    union = set.union(*sets)

    print(f"\ntop-5 stable across all three: {len(common)}/5  -> {sorted(common)}")
    print(f"appeared in any top-5: {len(union)} distinct clients")
    print("VERDICT: ranked list is defensible"
          if len(common) >= 4 else
          "VERDICT: top-5 churns - present an at-risk SET with bands, not a ranked list")

    assert len(common) >= 3, (
        f"only {len(common)}/5 of the top-5 survive the assumption sweep; "
        "the ranking would be an artefact of an unknowable input (PRD Q2)"
    )


# =====================================================================
# S1 - does goal ranking diverge from severity ranking?   *** THE GATE ***
# =====================================================================

def test_s1_rank_divergence():
    """
    THE GATE for the whole epic.

    Decision rule: >= 2 of the top 5 differ -> build the goal layer.
    ~0 divergence -> severity was already a sufficient proxy; ship the rules
    demo instead and stop.
    """
    assumptions = default_assumptions()

    by_goal = sorted(
        ((c.name, goal_probability(c, assumptions)) for c in BOOK),
        key=lambda x: x[1],                       # lowest P(goal) first
    )
    by_severity = sorted(
        ((c.name, severity_score(c)) for c in BOOK),
        key=lambda x: x[1],
        reverse=True,                             # highest severity first
    )

    print("\n\n=== S1: goal-ranked vs severity-ranked ===")
    print(f"{'#':>2}  {'GOAL-RANKED (recoverable goal risk)':<42} {'SEVERITY-RANKED (today)':<40}")
    for i in range(len(BOOK)):
        g_name, g_val = by_goal[i]
        s_name, s_val = by_severity[i]
        marker = " " if g_name == s_name else "*"
        print(f"{i+1:>2}{marker} {g_name + '  P(goal)=' + str(g_val):<42} "
              f"{s_name + '  score=' + str(s_val):<40}")

    goal_top5 = [n for n, _ in by_goal[:5]]
    sev_top5 = [n for n, _ in by_severity[:5]]
    differing = set(goal_top5) ^ set(sev_top5)
    new_in_goal = [n for n in goal_top5 if n not in sev_top5]

    print(f"\ngoal top-5    : {goal_top5}")
    print(f"severity top-5: {sev_top5}")
    print(f"clients surfaced by goal ranking that severity misses: {new_in_goal}")
    print(f"top-5 membership differences: {len(new_in_goal)} of 5")
    print("VERDICT: BUILD the goal layer - the orderings disagree materially"
          if len(new_in_goal) >= 2 else
          "VERDICT: STOP - severity is already a sufficient proxy; ship the rules demo")

    assert len(new_in_goal) >= 2, (
        f"only {len(new_in_goal)} of the top 5 differ; severity may already be a "
        "sufficient proxy - escalate before building the goal layer (PRD Q1)"
    )
