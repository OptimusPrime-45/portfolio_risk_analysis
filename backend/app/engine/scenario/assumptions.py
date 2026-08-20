"""
Default capital-market assumptions.

IMPORTANT - these are SEED DEFAULTS, not truth. Every value below is a governed,
versioned, admin-editable input (TICKET-2), and every projection displays the
assumption set that produced it. The product's claim is never "this is what the
market will do"; it is "this is what we assumed, and here is how much it matters".

Values are long-run NOMINAL Indian-market figures expressed in PERCENTAGE POINTS,
matching the threshold convention used throughout the rules engine (Readme S16).
"""

from decimal import Decimal
from typing import Dict, List, Sequence, Tuple

import numpy as np

from app.engine.contracts import CapitalMarketAssumptions


# Canonical asset classes. Mirrors the taxonomy used by the rules engine and by
# model_portfolios / model_allocations (Readme S16).
ASSET_CLASSES: Tuple[str, ...] = ("equity", "debt", "cash", "alternate")


# --- Default assumption values -------------------------------------------------
# Source note: long-run nominal figures broadly consistent with Indian market
# history (Nifty-type equity, gilt/corporate debt, liquid funds). Deliberately
# round numbers - they are starting points for the admin to govern, and 11.0 is
# the equity figure the demo scene lowers to 8.0 to show model risk.

DEFAULT_EXPECTED_RETURNS: Dict[str, Decimal] = {
    "equity": Decimal("11.0"),     # long-run nominal equity
    "debt": Decimal("7.0"),        # gilt / high-grade corporate blend
    "cash": Decimal("5.0"),        # liquid funds / sweep
    "alternate": Decimal("9.0"),   # REITs / gold / other
}

DEFAULT_VOLATILITIES: Dict[str, Decimal] = {
    "equity": Decimal("16.0"),
    "debt": Decimal("5.0"),
    "cash": Decimal("1.0"),        # not zero: even liquid funds move a little
    "alternate": Decimal("14.0"),
}

# Stored one direction only; CapitalMarketAssumptions.correlation() reads both.
DEFAULT_CORRELATIONS: Dict[Tuple[str, str], Decimal] = {
    ("equity", "debt"): Decimal("0.15"),
    ("equity", "cash"): Decimal("0.00"),
    ("equity", "alternate"): Decimal("0.60"),
    ("debt", "cash"): Decimal("0.30"),
    ("debt", "alternate"): Decimal("0.10"),
    ("cash", "alternate"): Decimal("0.00"),
}

# Concentration volatility premium coefficient. A portfolio at exactly 100% over
# its configured limits gets a 50% volatility uplift at k = 0.5.
# GUESS until spike S3 calibrates it - see the plan's open questions.
DEFAULT_CONCENTRATION_K: Decimal = Decimal("0.5")

DEFAULT_ASSUMPTION_SET_ID: str = "seed-default"
DEFAULT_ASSUMPTION_VERSION: int = 1


def default_assumptions() -> CapitalMarketAssumptions:
    """Build the seeded default assumption set."""
    return CapitalMarketAssumptions(
        assumption_set_id=DEFAULT_ASSUMPTION_SET_ID,
        version=DEFAULT_ASSUMPTION_VERSION,
        expected_returns=dict(DEFAULT_EXPECTED_RETURNS),
        volatilities=dict(DEFAULT_VOLATILITIES),
        correlations=dict(DEFAULT_CORRELATIONS),
        concentration_k=DEFAULT_CONCENTRATION_K,
    )


def scaled_assumptions(
    base: CapitalMarketAssumptions,
    equity_return: Decimal,
    *,
    version: int,
    assumption_set_id: str = DEFAULT_ASSUMPTION_SET_ID,
) -> CapitalMarketAssumptions:
    """
    Return a copy of `base` with the equity expected return replaced.

    This is the shape of the demo's closing scene (equity 11% -> 8%) and of the
    low/base/high sweep used by spike S3, so it lives here rather than being
    re-improvised at each call site.
    """
    returns = dict(base.expected_returns)
    returns["equity"] = equity_return
    return CapitalMarketAssumptions(
        assumption_set_id=assumption_set_id,
        version=version,
        expected_returns=returns,
        volatilities=dict(base.volatilities),
        correlations=dict(base.correlations),
        concentration_k=base.concentration_k,
    )


def covariance_inputs(
    assumptions: CapitalMarketAssumptions,
    asset_classes: Sequence[str],
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Convert assumptions into float arrays for the numeric layer.

    This is the ONE place Decimal becomes float. Everything upstream of here is
    Decimal (money and percentages); everything downstream is float64.

    Returns:
        mu:    (n,) expected annual simple returns as FRACTIONS (0.11, not 11.0)
        cov:   (n, n) covariance matrix built from volatilities and correlations

    Raises:
        KeyError: if an asset class present in the portfolio has no assumption.
                  Deliberate - a silent default would understate risk.
    """
    n = len(asset_classes)
    mu = np.zeros(n, dtype=np.float64)
    sigma = np.zeros(n, dtype=np.float64)

    for i, ac in enumerate(asset_classes):
        if ac not in assumptions.expected_returns:
            raise KeyError(
                f"No expected return defined for asset class '{ac}' in assumption "
                f"set {assumptions.assumption_set_id} v{assumptions.version}."
            )
        if ac not in assumptions.volatilities:
            raise KeyError(
                f"No volatility defined for asset class '{ac}' in assumption set "
                f"{assumptions.assumption_set_id} v{assumptions.version}."
            )
        mu[i] = float(assumptions.expected_returns[ac]) / 100.0
        sigma[i] = float(assumptions.volatilities[ac]) / 100.0

    cov = np.zeros((n, n), dtype=np.float64)
    for i, ac_i in enumerate(asset_classes):
        for j, ac_j in enumerate(asset_classes):
            rho = 1.0 if i == j else float(assumptions.correlation(ac_i, ac_j))
            cov[i, j] = rho * sigma[i] * sigma[j]

    return mu, cov


def known_asset_classes(assumptions: CapitalMarketAssumptions) -> List[str]:
    """Asset classes this assumption set can price, in canonical order."""
    return [ac for ac in ASSET_CLASSES if ac in assumptions.expected_returns]
