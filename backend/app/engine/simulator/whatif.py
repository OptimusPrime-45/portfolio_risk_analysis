"""
Pure what-if: apply a candidate move to a portfolio and return a NEW context.

One function serves both purposes the architecture called for - pricing
candidate moves during an analysis run, and the advisor's interactive simulator.
Neither persists anything; both feed a mutated PortfolioContext through the same
engine that produced the original numbers.

INVARIANTS
----------
  * The input context is never mutated (snapshot immutability).
  * Total portfolio value is preserved - a move is a REALLOCATION, not a
    contribution. If a move ever changed the total, the resulting probability
    would improve for the wrong reason.
  * Weights are recomputed from values, never carried over.
"""

from copy import deepcopy
from decimal import ROUND_HALF_UP, Decimal
from typing import Dict, List

from app.engine.contracts import (
    CandidateMove,
    HoldingContext,
    MoveLeg,
    PortfolioContext,
)
from app.engine.metrics.aggregator import MetricsAggregator


WEIGHT_QUANTIZE = Decimal("0.0001")
MONEY_QUANTIZE = Decimal("0.01")

#: Prefix for positions the move creates because the destination asset class
#: holds nothing yet. Recognisable so the UI can label it as a placeholder
#: rather than implying a specific instrument recommendation.
SYNTHETIC_HOLDING_PREFIX = "synthetic:"


def apply_move(context: PortfolioContext, move: CandidateMove) -> PortfolioContext:
    """
    Return a new PortfolioContext with the move applied.

    Sell legs reduce existing holdings; buy legs increase existing holdings or
    create a synthetic placeholder when the destination class is empty. Weights
    and aggregates are recomputed afterwards.
    """
    new_context = _clone(context)
    by_id: Dict[str, HoldingContext] = {h.holding_id: h for h in new_context.holdings}

    # 1. Sells - never take more than the position actually holds.
    for leg in move.sells:
        holding = by_id.get(leg.holding_id)
        if holding is None:
            continue
        reduction = min(leg.amount, holding.current_value)
        holding.current_value = _q_money(holding.current_value - reduction)

    # 2. Buys - top up an existing position, or open a placeholder.
    for leg in move.buys:
        holding = by_id.get(leg.holding_id)
        if holding is not None:
            holding.current_value = _q_money(holding.current_value + leg.amount)
            continue

        placeholder = HoldingContext(
            holding_id=leg.holding_id,
            instrument_id=leg.holding_id,
            instrument_name=leg.name,
            asset_class=leg.asset_class,
            sector=leg.sector,
            current_value=_q_money(leg.amount),
            invested_value=_q_money(leg.amount),
            weight_pct=Decimal("0"),
        )
        new_context.holdings.append(placeholder)
        by_id[leg.holding_id] = placeholder

    # 3. Drop positions the move fully liquidated - a zero-value holding would
    #    otherwise linger in contributing-holdings lists and diversification counts.
    new_context.holdings = [
        h for h in new_context.holdings if h.current_value > Decimal("0")
    ]

    # 4. A move reallocates; it never adds money. Recompute the total from the
    #    positions so rounding in the legs cannot drift the portfolio value.
    new_context.total_current_value = _q_money(
        sum((h.current_value for h in new_context.holdings), Decimal("0"))
    )

    recompute_weights(new_context)
    return new_context


def recompute_weights(context: PortfolioContext) -> PortfolioContext:
    """
    Recalculate every holding's weight from its value, then re-aggregate.

    MetricsAggregator derives the by-asset-class and by-sector dictionaries but
    does NOT set holding.weight_pct (ingestion does that). Both are read
    downstream - the concentration premium uses holding weights, the wealth
    process uses asset-class weights - so both must be refreshed here.
    """
    total = context.total_current_value

    if total <= Decimal("0"):
        for holding in context.holdings:
            holding.weight_pct = Decimal("0")
        MetricsAggregator.calculate_aggregates(context)
        return context

    for holding in context.holdings:
        holding.weight_pct = (
            (holding.current_value / total) * Decimal("100")
        ).quantize(WEIGHT_QUANTIZE, rounding=ROUND_HALF_UP)

    MetricsAggregator.calculate_aggregates(context)
    return context


def pro_rata_legs(
    holdings: List[HoldingContext],
    amount: Decimal,
) -> List[MoveLeg]:
    """
    Split `amount` across `holdings` in proportion to their current value.

    Used for both sides of a move: selling out of a concentrated sector spreads
    across the holdings that caused it, and buying into an asset class spreads
    across what is already held there. Proportional rather than largest-first,
    because a move that empties one position and leaves another untouched is not
    what an advisor would actually do.

    Rounding residue is placed on the largest leg so the legs sum EXACTLY to
    `amount` - otherwise the portfolio total drifts by a few paise per move.
    """
    eligible = [h for h in holdings if h.current_value > Decimal("0")]
    if not eligible or amount <= Decimal("0"):
        return []

    total = sum((h.current_value for h in eligible), Decimal("0"))
    if total <= Decimal("0"):
        return []

    legs: List[MoveLeg] = []
    allocated = Decimal("0")

    for holding in eligible:
        share = _q_money(amount * (holding.current_value / total))
        allocated += share
        legs.append(
            MoveLeg(
                holding_id=holding.holding_id,
                name=holding.instrument_name,
                asset_class=holding.asset_class,
                amount=share,
                sector=holding.sector,
            )
        )

    residue = _q_money(amount - allocated)
    if residue != Decimal("0") and legs:
        largest = max(range(len(legs)), key=lambda i: legs[i].amount)
        legs[largest] = MoveLeg(
            holding_id=legs[largest].holding_id,
            name=legs[largest].name,
            asset_class=legs[largest].asset_class,
            amount=_q_money(legs[largest].amount + residue),
            sector=legs[largest].sector,
        )

    return [leg for leg in legs if leg.amount > Decimal("0")]


def synthetic_leg(asset_class: str, amount: Decimal, sector: str | None = None) -> MoveLeg:
    """
    A destination position for an asset class the portfolio does not hold yet.

    Named as a placeholder on purpose: the system proposes an ALLOCATION, never
    a specific instrument. Security selection is an explicit non-goal.
    """
    return MoveLeg(
        holding_id=f"{SYNTHETIC_HOLDING_PREFIX}{asset_class}",
        name=f"Model allocation - {asset_class}",
        asset_class=asset_class,
        amount=_q_money(amount),
        sector=sector,
    )


def _clone(context: PortfolioContext) -> PortfolioContext:
    """
    Deep copy so the caller's context is untouched.

    PortfolioContext and HoldingContext are both mutable dataclasses, so a
    shallow copy would let a priced what-if silently rewrite the real snapshot.
    """
    return PortfolioContext(
        portfolio_id=context.portfolio_id,
        snapshot_id=context.snapshot_id,
        as_of_date=context.as_of_date,
        total_current_value=context.total_current_value,
        total_invested_value=context.total_invested_value,
        cash_balance=context.cash_balance,
        holdings=deepcopy(context.holdings),
        weights_by_asset_class=dict(context.weights_by_asset_class),
        weights_by_sector=dict(context.weights_by_sector),
    )


def _q_money(value: Decimal) -> Decimal:
    return value.quantize(MONEY_QUANTIZE, rounding=ROUND_HALF_UP)
