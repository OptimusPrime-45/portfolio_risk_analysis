"""
The goal pass - a pure second pass over an unchanged analysis run.

The existing pipeline (normalise -> metrics -> rules -> score -> insights) is not
touched. This consumes its FINDINGS and adds:

    findings          -> candidate moves (destination = model allocation)
    portfolio + goal + assumptions -> baseline P(goal)
    each candidate    -> apply move -> P(goal) after -> delta-P

Keeping it pure means analysis_service does only I/O around it, and the whole
thing is testable with no database - which is how the keystone gets verified
before Postgres exists.

WHY IT NEVER RAISES ON BAD DATA
-------------------------------
A projection that cannot be computed must not fail the analysis run. The rules
half still produced real insights, and losing them because an asset class has no
assumption would be a worse outcome than reporting no probability. Every skip
returns a NAMED reason instead, so the UI can say why rather than showing a
blank.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Dict, List, Optional, Sequence

from app.engine.contracts import (
    CapitalMarketAssumptions,
    GoalContext,
    GoalProjection,
    MovePricing,
    PortfolioContext,
    RuleFinding,
)
from app.engine.scenario.candidates import (
    best_candidate,
    generate_candidates,
    price_candidates,
)
from app.engine.scenario.process import UnknownAssetClassError, WealthProcess
from app.engine.scenario.projection import project_analytic
from app.engine.scenario.simulator import project_monte_carlo


# Projection status values, persisted on the run so "no number" is explainable.
STATUS_SUCCESS = "success"
STATUS_NO_GOAL = "no_goal"
STATUS_NO_ASSUMPTIONS = "no_assumptions"
STATUS_UNPRICEABLE = "unpriceable"
STATUS_EMPTY_PORTFOLIO = "empty_portfolio"


@dataclass
class GoalPassResult:
    """
    Everything the goal pass produced, or a named reason it produced nothing.

    `projection` is None whenever status != success. An investor with no goal is
    a normal, expected state - they must appear VISIBLY UNRANKED in the triage
    queue rather than being silently sorted to the bottom (PRD M6).
    """
    status: str
    projection: Optional[GoalProjection] = None
    priced_candidates: List[MovePricing] = field(default_factory=list)
    best: Optional[MovePricing] = None
    note: Optional[str] = None

    @property
    def succeeded(self) -> bool:
        return self.status == STATUS_SUCCESS


def run_goal_pass(
    portfolio: PortfolioContext,
    goal: Optional[GoalContext],
    assumptions: Optional[CapitalMarketAssumptions],
    findings: Sequence[RuleFinding],
    seed: int,
    max_sector_pct: Decimal,
    max_single_pct: Decimal,
    model_allocation: Optional[Dict[str, Any]] = None,
    drift_tolerance_pp: Optional[Decimal] = None,
    monte_carlo: bool = False,
    n_paths: int = 10_000,
) -> GoalPassResult:
    """
    Project the goal and price the candidate moves derived from the findings.

    Args:
        seed:         from derive_seed(snapshot_id, config_fingerprint)
        monte_carlo:  use the simulation path for the headline projection. The
                      analytic path is the default because the book-wide ranking
                      needs speed and consistency; MC is for a single client's
                      detail view.
    """
    if goal is None:
        return GoalPassResult(
            status=STATUS_NO_GOAL,
            note="No active goal for this investor; nothing to project against.",
        )

    if assumptions is None:
        return GoalPassResult(
            status=STATUS_NO_ASSUMPTIONS,
            note="No active capital-market assumption set; goal probability cannot be computed.",
        )

    if portfolio.total_current_value <= Decimal("0") or not portfolio.weights_by_asset_class:
        return GoalPassResult(
            status=STATUS_EMPTY_PORTFOLIO,
            note="Portfolio has no value to project.",
        )

    contributions = [goal.annual_contribution] * goal.horizon_years

    try:
        process = WealthProcess.from_portfolio(
            portfolio, assumptions, max_sector_pct, max_single_pct
        )
    except UnknownAssetClassError as exc:
        # Surfaced as data completeness, not a crash. Unmapped instruments are
        # bucketed as "Unclassified" upstream (Readme S17) and legitimately have
        # no assumption - the honest answer is "we cannot price this", not zero.
        return GoalPassResult(
            status=STATUS_UNPRICEABLE,
            note=f"Portfolio holds an asset class with no assumption: {exc}",
        )
    except ValueError as exc:
        return GoalPassResult(status=STATUS_UNPRICEABLE, note=str(exc))

    if monte_carlo:
        projection = project_monte_carlo(
            process, portfolio.total_current_value, contributions,
            goal.target_amount, seed=seed, n_paths=n_paths,
        )
    else:
        projection = project_analytic(
            process, portfolio.total_current_value, contributions,
            goal.target_amount, seed=seed,
        )

    moves = generate_candidates(
        findings,
        portfolio,
        model_allocation=model_allocation,
        drift_tolerance_pp=drift_tolerance_pp,
        max_single_pct=max_single_pct,
    )

    priced: List[MovePricing] = []
    if moves:
        priced = price_candidates(
            moves, portfolio, goal, assumptions, max_sector_pct, max_single_pct
        )

    return GoalPassResult(
        status=STATUS_SUCCESS,
        projection=projection,
        priced_candidates=priced,
        best=best_candidate(priced),
    )


def move_to_dict(move) -> Dict[str, Any]:
    """
    JSON-safe representation of a candidate move.

    Decimals become strings rather than floats: these are rupee amounts the
    advisor's simulator will replay, and float round-tripping would put the
    replayed move a few paise away from the priced one.
    """
    def leg(item):
        return {
            "holding_id": item.holding_id,
            "name": item.name,
            "asset_class": item.asset_class,
            "sector": item.sector,
            "amount": str(item.amount),
        }

    return {
        "move_id": move.move_id,
        "source_rule_code": move.source_rule_code,
        "dimension": move.dimension.value,
        "dimension_value": move.dimension_value,
        "kind": move.kind,
        "amount": str(move.amount),
        "rationale": move.rationale,
        "sells": [leg(x) for x in move.sells],
        "buys": [leg(x) for x in move.buys],
    }
