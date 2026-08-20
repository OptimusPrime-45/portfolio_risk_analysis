"""
Concentration volatility premium.

WHY THIS EXISTS
---------------
Simulation runs at asset-class granularity. That means a move which sells one
sector and buys another WITHIN equity leaves asset-class weights identical - so
SECTOR_CONCENTRATION and SINGLE_STOCK_CONCENTRATION would price at exactly
delta-P = 0, including the brief's flagship demo scenario. That is both a bad
demo and a wrong model: de-concentrating genuinely does reduce risk.

The premium lets a within-equity move register:

    sigma_adjusted = sigma_assetmix * (1 + k * concentration)

CRITICAL PROPERTY
-----------------
A portfolio inside its configured limits gets concentration == 0, and therefore
NO premium at all. That is the whole defensibility argument - the model only
penalises breaches the rules engine would already flag, never compliant
portfolios. It is asserted in the unit tests and must stay true.

This is the most questionable modelling choice in the epic, which is why `k` is
an admin-governed, versioned, displayed assumption rather than a buried constant.
"""

from decimal import Decimal
from typing import Optional

from app.engine.contracts import PortfolioContext


def _normalised_excess(observed_pct: Decimal, threshold_pct: Decimal) -> Decimal:
    """
    How far past its limit a weight sits, as a fraction of the limit.

    30% observed against a 30% limit -> 0.0
    42% observed against a 30% limit -> 0.4
    Anything at or under the limit    -> 0.0 (never negative)
    """
    if threshold_pct <= Decimal("0"):
        # Guardrail mirroring prioritiser.calculate_score: a zero threshold is a
        # config error, not a licence to divide by zero.
        return Decimal("1") if observed_pct > Decimal("0") else Decimal("0")

    excess = (observed_pct - threshold_pct) / threshold_pct
    return excess if excess > Decimal("0") else Decimal("0")


def max_sector_weight(portfolio: PortfolioContext) -> Decimal:
    """
    Largest sector weight, in percentage points.

    Reads the pre-computed aggregation from MetricsAggregator - never recomputes
    it. Returns 0 when there are no classified sectors (e.g. an all-cash or
    all-debt portfolio), rather than raising.
    """
    if not portfolio.weights_by_sector:
        return Decimal("0")
    return max(portfolio.weights_by_sector.values())


#: Asset classes that carry idiosyncratic concentration risk. A large government
#: bond or liquid-fund position is a big position, but it is not the kind of
#: single-name risk this premium models - and penalising it would tag a
#: deliberately conservative portfolio as risky, which is the opposite of true.
_CONCENTRATION_RISK_CLASSES = frozenset({"equity", "alternate"})


def max_single_holding_weight(portfolio: PortfolioContext) -> Decimal:
    """
    Largest single-instrument weight among risk-bearing holdings, in pp.

    Only equity and alternate holdings count - see _CONCENTRATION_RISK_CLASSES.
    A portfolio of nothing but debt and cash returns 0, because there is no
    idiosyncratic concentration for the premium to price.
    """
    risky = [
        h.weight_pct
        for h in portfolio.holdings
        if h.asset_class in _CONCENTRATION_RISK_CLASSES
    ]
    if not risky:
        return Decimal("0")
    return max(risky)


def concentration_factor(
    portfolio: PortfolioContext,
    max_sector_pct: Decimal,
    max_single_pct: Decimal,
    *,
    sector_weight: Decimal = Decimal("0.5"),
    single_weight: Decimal = Decimal("0.5"),
) -> Decimal:
    """
    Concentration score in [0, 1] for the volatility premium.

        e_sector = max(0, (max_sector_weight - max_sector_pct) / max_sector_pct)
        e_single = max(0, (max_single_weight - max_single_pct) / max_single_pct)
        c        = clamp(0.5*e_sector + 0.5*e_single, 0, 1)

    Args:
        portfolio:      normalised context WITH aggregates already computed
        max_sector_pct: the investor's configured sector limit, in pp (e.g. 30)
        max_single_pct: the investor's configured single-holding limit, in pp

    Note: HHI is deliberately excluded from the MVP blend. It would assign a
    non-zero score to portfolios that are inside their limits, which would break
    the zero-premium-when-compliant property above.
    """
    e_sector = _normalised_excess(max_sector_weight(portfolio), max_sector_pct)
    e_single = _normalised_excess(max_single_holding_weight(portfolio), max_single_pct)

    blended = (sector_weight * e_sector) + (single_weight * e_single)

    if blended <= Decimal("0"):
        return Decimal("0")
    if blended >= Decimal("1"):
        return Decimal("1")
    return blended


def adjusted_volatility(
    base_volatility: float,
    concentration: Decimal,
    concentration_k: Decimal,
) -> float:
    """
    Apply the premium: sigma_adj = sigma * (1 + k * c).

    Float in, float out - this sits on the numeric side of the Decimal boundary.
    With concentration == 0 this returns base_volatility EXACTLY (no float drift),
    which is what makes the compliant-portfolio test assert exact equality.
    """
    if concentration <= Decimal("0"):
        return base_volatility
    return base_volatility * (1.0 + float(concentration_k) * float(concentration))
