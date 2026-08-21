"""
Candidate moves: turning rule findings into priceable actions.

THE DESIGN IN ONE LINE
----------------------
Rules identify the problem, the model portfolio defines the destination, and
simulation prices the improvement. The system never invents an action - every
candidate traces back to a threshold breach the rules engine already found and
can explain, which is what makes it defensible without a black box.

THE GUARDRAIL
-------------
Pricing on raw delta-P alone is unsafe. Terminal wealth is right-skewed, so for
a target ABOVE the median outcome - a client who is behind - a mean-preserving
INCREASE in volatility raises P(goal). Ranking on delta-P would therefore
recommend more concentration to exactly the clients who can least afford it.

So eligibility is decided by RISK, not by delta: a move that raises portfolio
volatility is never eligible, however attractive its probability change looks.
Delta-P then ranks the moves that survive.
"""

from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, List, Optional, Sequence

from app.engine.contracts import (
    CandidateMove,
    CapitalMarketAssumptions,
    DimensionType,
    GoalContext,
    HoldingContext,
    MoveLeg,
    MovePricing,
    PortfolioContext,
    RuleFinding,
)
from app.engine.rules.asset_allocation_mismatch import AssetAllocationMismatchRule
from app.engine.scenario.concentration import concentration_factor
from app.engine.scenario.process import WealthProcess
from app.engine.scenario.projection import project_analytic
from app.engine.simulator.whatif import (
    apply_move,
    pro_rata_legs,
    synthetic_leg,
)


MONEY_QUANTIZE = Decimal("0.01")
PROBABILITY_QUANTIZE = Decimal("0.0001")
VOLATILITY_QUANTIZE = Decimal("0.000001")

#: Float comparison tolerance for "did volatility go up?".
VOLATILITY_EPSILON = 1e-12

CASH_ASSET_CLASS = "cash"

KIND_INTRA_CLASS = "intra_class"
KIND_CROSS_CLASS = "cross_class"


# =====================================================================
# Generation
# =====================================================================

def generate_candidates(
    findings: Sequence[RuleFinding],
    portfolio: PortfolioContext,
    model_allocation: Optional[Dict[str, Any]] = None,
    drift_tolerance_pp: Optional[Decimal] = None,
    max_single_pct: Optional[Decimal] = None,
) -> List[CandidateMove]:
    """
    One candidate move per finding, where a move can be constructed.

    A finding with no expressible move (nothing to sell, nowhere to buy) is
    skipped rather than turned into an empty action.
    """
    model_allocation = model_allocation or {}
    candidates: List[CandidateMove] = []

    for index, finding in enumerate(findings):
        move = _candidate_for_finding(
            finding, portfolio, model_allocation, drift_tolerance_pp, index,
            max_single_pct,
        )
        if move is not None:
            candidates.append(move)

    return candidates


def _candidate_for_finding(
    finding: RuleFinding,
    portfolio: PortfolioContext,
    model_allocation: Dict[str, Any],
    drift_tolerance_pp: Optional[Decimal],
    index: int,
    max_single_pct: Optional[Decimal] = None,
) -> Optional[CandidateMove]:
    amount = _q_money(finding.affected_amount)
    if amount <= Decimal("0"):
        return None

    move_id = f"{finding.rule_code}:{finding.dimension_value}:{index}"

    if finding.rule_code == "SECTOR_CONCENTRATION":
        return _intra_class_move(
            finding, portfolio, amount, move_id,
            sold=[h for h in portfolio.holdings if h.sector == finding.dimension_value],
            max_single_pct=max_single_pct,
            rationale=(
                f"Trim Rs.{amount:,.2f} of {finding.dimension_value} exposure and "
                f"redeploy within the same asset class."
            ),
        )

    if finding.rule_code == "SINGLE_STOCK_CONCENTRATION":
        return _intra_class_move(
            finding, portfolio, amount, move_id,
            sold=[
                h for h in portfolio.holdings
                if h.instrument_name == finding.dimension_value
            ],
            max_single_pct=max_single_pct,
            rationale=(
                f"Trim Rs.{amount:,.2f} of {finding.dimension_value} and redeploy "
                f"across other holdings in the same asset class."
            ),
        )

    if finding.rule_code == "IDLE_CASH":
        return _cross_class_move(
            finding, portfolio, amount, move_id, model_allocation, drift_tolerance_pp,
            source_asset_classes=[CASH_ASSET_CLASS],
            exclude_destinations={CASH_ASSET_CLASS},
            rationale=(
                f"Deploy Rs.{amount:,.2f} of idle cash toward the model allocation."
            ),
        )

    if finding.rule_code == "ASSET_ALLOCATION_MISMATCH":
        direction = (finding.evidence or {}).get("breach", {}).get("direction")
        if direction == "over":
            source_classes = [finding.dimension_value]
            exclude = {finding.dimension_value}
            rationale = (
                f"Rebalance Rs.{amount:,.2f} out of {finding.dimension_value} and "
                f"back toward the model allocation."
            )
        else:
            # Underweight: the money has to come from whatever is above target.
            source_classes = _overweight_classes(
                portfolio, model_allocation, drift_tolerance_pp,
                exclude={finding.dimension_value},
            )
            exclude = set(portfolio.weights_by_asset_class) - {finding.dimension_value}
            rationale = (
                f"Rebalance Rs.{amount:,.2f} into {finding.dimension_value} from "
                f"asset classes that are above their model band."
            )
        return _cross_class_move(
            finding, portfolio, amount, move_id, model_allocation, drift_tolerance_pp,
            source_asset_classes=source_classes,
            exclude_destinations=exclude,
            rationale=rationale,
            forced_destination=(
                finding.dimension_value if direction != "over" else None
            ),
        )

    return None


def _intra_class_move(
    finding: RuleFinding,
    portfolio: PortfolioContext,
    amount: Decimal,
    move_id: str,
    sold: List[HoldingContext],
    rationale: str,
    max_single_pct: Optional[Decimal] = None,
) -> Optional[CandidateMove]:
    """
    Sell the concentrated position, buy the rest of the SAME asset class.

    Asset-class weights are deliberately unchanged, so the entire effect flows
    through the concentration volatility premium. This is the move family that
    would price at exactly zero without that premium.
    """
    sellable = [h for h in sold if h.current_value > Decimal("0")]
    if not sellable:
        return None

    available = sum((h.current_value for h in sellable), Decimal("0"))
    amount = min(amount, available)
    if amount <= Decimal("0"):
        return None

    asset_class = _dominant_asset_class(sellable)
    sold_ids = {h.holding_id for h in sellable}

    destinations = [
        h for h in portfolio.holdings
        if h.asset_class == asset_class
        and h.holding_id not in sold_ids
        and h.current_value > Decimal("0")
    ]

    sells = pro_rata_legs(sellable, amount)
    if not sells:
        return None

    buys = _diversified_buy_legs(
        destinations=destinations,
        amount=amount,
        total_value=portfolio.total_current_value,
        max_single_pct=max_single_pct,
        asset_class=asset_class,
    )
    if not buys:
        return None

    return CandidateMove(
        move_id=move_id,
        source_rule_code=finding.rule_code,
        dimension=finding.dimension,
        dimension_value=finding.dimension_value,
        amount=amount,
        sells=sells,
        buys=buys,
        kind=KIND_INTRA_CLASS,
        rationale=rationale,
    )


def _diversified_buy_legs(
    destinations: List[HoldingContext],
    amount: Decimal,
    total_value: Decimal,
    max_single_pct: Optional[Decimal],
    asset_class: str,
) -> List[MoveLeg]:
    """
    Spread money across existing holdings WITHOUT creating a new breach.

    Naive pro-rata redeployment concentrates into whatever few positions the
    class already holds - fixing a 42% sector breach by taking one holding from
    21% to 27% is not a risk reduction, it is the same risk wearing a different
    label. Each destination is therefore capped at the single-holding limit and
    the overflow goes to a diversified placeholder, which is what an advisor
    would actually propose.

    A move is value-neutral, so the pre-move total is the correct denominator.
    """
    if amount <= Decimal("0"):
        return []

    if not destinations:
        return [synthetic_leg(asset_class, amount, sector="Diversified")]

    if max_single_pct is None or total_value <= Decimal("0"):
        return pro_rata_legs(destinations, amount)

    cap_value = (max_single_pct / Decimal("100")) * total_value
    headroom = {
        h.holding_id: max(cap_value - h.current_value, Decimal("0"))
        for h in destinations
    }

    total_headroom = sum(headroom.values(), Decimal("0"))
    if total_headroom <= Decimal("0"):
        return [synthetic_leg(asset_class, amount, sector="Diversified")]

    distributable = min(amount, total_headroom)
    legs = [
        leg for leg in pro_rata_legs(destinations, distributable)
        if leg.amount <= headroom.get(leg.holding_id, Decimal("0"))
    ]

    # Anything a cap turned away joins the overflow rather than being dropped.
    placed = sum((leg.amount for leg in legs), Decimal("0"))
    overflow = amount - placed
    if overflow > Decimal("0"):
        legs.append(synthetic_leg(asset_class, overflow, sector="Diversified"))

    return legs


def _cross_class_move(
    finding: RuleFinding,
    portfolio: PortfolioContext,
    amount: Decimal,
    move_id: str,
    model_allocation: Dict[str, Any],
    drift_tolerance_pp: Optional[Decimal],
    source_asset_classes: Sequence[str],
    exclude_destinations: set,
    rationale: str,
    forced_destination: Optional[str] = None,
) -> Optional[CandidateMove]:
    """Sell from one or more asset classes, buy toward the model allocation."""
    sellable = [
        h for h in portfolio.holdings
        if h.asset_class in set(source_asset_classes) and h.current_value > Decimal("0")
    ]
    if not sellable:
        return None

    available = sum((h.current_value for h in sellable), Decimal("0"))
    amount = min(amount, available)
    if amount <= Decimal("0"):
        return None

    sells = pro_rata_legs(sellable, amount)
    if not sells:
        return None

    if forced_destination:
        targets = {forced_destination: Decimal("1")}
    else:
        targets = _destination_weights(
            portfolio, model_allocation, drift_tolerance_pp, exclude_destinations
        )
    if not targets:
        return None

    buys = _buy_legs_for_targets(portfolio, targets, amount, exclude_ids={
        leg.holding_id for leg in sells
    })
    if not buys:
        return None

    return CandidateMove(
        move_id=move_id,
        source_rule_code=finding.rule_code,
        dimension=finding.dimension,
        dimension_value=finding.dimension_value,
        amount=amount,
        sells=sells,
        buys=buys,
        kind=KIND_CROSS_CLASS,
        rationale=rationale,
    )


def _destination_weights(
    portfolio: PortfolioContext,
    model_allocation: Dict[str, Any],
    drift_tolerance_pp: Optional[Decimal],
    exclude: set,
) -> Dict[str, Decimal]:
    """
    How to split incoming money across asset classes.

    Priority is the SHORTFALL against each class's model target, so the money
    goes where the portfolio is furthest from where it should be. With no
    shortfall anywhere (or no model), it falls back to the model's target
    weights, and failing that returns nothing rather than guessing.
    """
    shortfalls: Dict[str, Decimal] = {}
    targets: Dict[str, Decimal] = {}

    for asset_class, band in (model_allocation or {}).items():
        if asset_class in exclude:
            continue
        bounds = AssetAllocationMismatchRule._resolve_band(band, drift_tolerance_pp)
        if bounds is None:
            continue
        min_pct, target_pct, max_pct = bounds
        reference = target_pct if target_pct is not None else (min_pct + max_pct) / Decimal("2")
        targets[asset_class] = reference

        observed = portfolio.weights_by_asset_class.get(asset_class, Decimal("0"))
        gap = reference - observed
        if gap > Decimal("0"):
            shortfalls[asset_class] = gap

    if shortfalls:
        return shortfalls
    if targets:
        return targets
    return {}


def _overweight_classes(
    portfolio: PortfolioContext,
    model_allocation: Dict[str, Any],
    drift_tolerance_pp: Optional[Decimal],
    exclude: set,
) -> List[str]:
    """Asset classes sitting above their model band - the fundable sources."""
    over: List[str] = []
    for asset_class, band in (model_allocation or {}).items():
        if asset_class in exclude:
            continue
        bounds = AssetAllocationMismatchRule._resolve_band(band, drift_tolerance_pp)
        if bounds is None:
            continue
        _, _, max_pct = bounds
        observed = portfolio.weights_by_asset_class.get(asset_class, Decimal("0"))
        if observed > max_pct:
            over.append(asset_class)
    return over


def _buy_legs_for_targets(
    portfolio: PortfolioContext,
    targets: Dict[str, Decimal],
    amount: Decimal,
    exclude_ids: set,
) -> List[MoveLeg]:
    total_weight = sum(targets.values(), Decimal("0"))
    if total_weight <= Decimal("0"):
        return []

    legs: List[MoveLeg] = []
    allocated = Decimal("0")
    ordered = sorted(targets.items())

    for position, (asset_class, weight) in enumerate(ordered):
        is_last = position == len(ordered) - 1
        share = amount - allocated if is_last else _q_money(amount * (weight / total_weight))
        allocated += share
        if share <= Decimal("0"):
            continue

        existing = [
            h for h in portfolio.holdings
            if h.asset_class == asset_class
            and h.current_value > Decimal("0")
            and h.holding_id not in exclude_ids
        ]
        if existing:
            legs.extend(pro_rata_legs(existing, share))
        else:
            legs.append(synthetic_leg(asset_class, share))

    return legs


def _dominant_asset_class(holdings: Sequence[HoldingContext]) -> str:
    totals: Dict[str, Decimal] = {}
    for holding in holdings:
        totals[holding.asset_class] = totals.get(holding.asset_class, Decimal("0")) + holding.current_value
    return max(totals.items(), key=lambda kv: kv[1])[0]


# =====================================================================
# Pricing
# =====================================================================

def price_candidate(
    move: CandidateMove,
    portfolio: PortfolioContext,
    goal: GoalContext,
    assumptions: CapitalMarketAssumptions,
    max_sector_pct: Decimal,
    max_single_pct: Decimal,
    contributions: Optional[Sequence[Decimal]] = None,
) -> MovePricing:
    """
    Price one move by re-simulating the portfolio with it applied.

    Uses the ANALYTIC path on both sides: the comparison must be like-for-like,
    and Monte Carlo sampling noise (~0.005 at 10k paths) is the same order as
    the deltas being measured, which would make small differences meaningless.
    """
    if contributions is None:
        contributions = [goal.annual_contribution] * goal.horizon_years

    before_process = WealthProcess.from_portfolio(
        portfolio, assumptions, max_sector_pct, max_single_pct
    )
    before = project_analytic(
        before_process, portfolio.total_current_value, contributions, goal.target_amount
    )

    after_portfolio = apply_move(portfolio, move)
    after_process = WealthProcess.from_portfolio(
        after_portfolio, assumptions, max_sector_pct, max_single_pct
    )
    after = project_analytic(
        after_process, after_portfolio.total_current_value, contributions, goal.target_amount
    )

    eligible = True
    reason: Optional[str] = None

    # THE GUARDRAIL.
    #
    # The pathology is specific: a mean-preserving increase in variance raises
    # P(goal) only when the target sits ABOVE the median outcome - i.e. for a
    # client who is behind. Below the median, added variance REDUCES P, so a
    # volatility-increasing move that still helps must be helping through
    # expected return, which is ordinary, defensible advice.
    #
    # An earlier version refused every volatility-increasing move outright.
    # Running it against real data showed why that is wrong: deploying idle cash
    # ALWAYS raises volatility, so IDLE_CASH could never be recommended to
    # anyone - the guardrail was blocking exactly the advice an advisor should
    # be giving an on-track client.
    raises_volatility = after_process.sigma_adj > before_process.sigma_adj + VOLATILITY_EPSILON
    behind_goal = float(goal.target_amount) > float(before.median)

    if raises_volatility and behind_goal:
        eligible = False
        reason = (
            "Move increases portfolio volatility, and this client's target is "
            "already above their median outcome. Added risk raises P(goal) here "
            "only by widening the range of outcomes - recommending it to a "
            "client who is behind is not defensible advice."
        )
    elif after.probability == before.probability and after_process.sigma_adj == before_process.sigma_adj:
        eligible = False
        reason = "Move changes neither risk nor goal probability."

    return MovePricing(
        move=move,
        probability_before=before.probability,
        probability_after=after.probability,
        delta_probability=(after.probability - before.probability).quantize(
            PROBABILITY_QUANTIZE, rounding=ROUND_HALF_UP
        ),
        volatility_before=_q_vol(before_process.sigma_adj),
        volatility_after=_q_vol(after_process.sigma_adj),
        concentration_before=concentration_factor(portfolio, max_sector_pct, max_single_pct),
        concentration_after=concentration_factor(after_portfolio, max_sector_pct, max_single_pct),
        eligible=eligible,
        ineligible_reason=reason,
    )


def price_candidates(
    moves: Sequence[CandidateMove],
    portfolio: PortfolioContext,
    goal: GoalContext,
    assumptions: CapitalMarketAssumptions,
    max_sector_pct: Decimal,
    max_single_pct: Decimal,
) -> List[MovePricing]:
    """Price every move; eligible ones first, then by probability recovered."""
    contributions = [goal.annual_contribution] * goal.horizon_years
    priced = [
        price_candidate(
            move, portfolio, goal, assumptions,
            max_sector_pct, max_single_pct, contributions,
        )
        for move in moves
    ]
    priced.sort(key=lambda p: (not p.eligible, -p.delta_probability))
    return priced


def best_candidate(priced: Sequence[MovePricing]) -> Optional[MovePricing]:
    """
    The move to show the advisor: the eligible one recovering the most goal
    probability. Returns None when nothing is eligible - which is a real answer,
    not a failure, and must be surfaced rather than defaulted to the best
    ineligible move.
    """
    eligible = [p for p in priced if p.eligible]
    if not eligible:
        return None
    return max(eligible, key=lambda p: p.delta_probability)


def _q_money(value: Decimal) -> Decimal:
    return value.quantize(MONEY_QUANTIZE, rounding=ROUND_HALF_UP)


def _q_vol(value: float) -> Decimal:
    return Decimal(str(value)).quantize(VOLATILITY_QUANTIZE, rounding=ROUND_HALF_UP)
