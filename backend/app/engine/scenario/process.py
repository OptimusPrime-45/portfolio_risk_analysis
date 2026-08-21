"""
The wealth process - the single model both evaluation paths share.

Calibration happens here ONCE. projection.py (analytic) and simulator.py (Monte
Carlo) both consume the resulting mu_log / sigma_log. Neither recalibrates. That
is what makes the hybrid safe: they are two evaluations of one model, not two
engines that must be kept in agreement.

MODEL ASSUMPTION
----------------
The portfolio is REBALANCED ANNUALLY TO FIXED WEIGHTS. This is what collapses a
four-asset-class problem to a one-dimensional process: with fixed weights the
portfolio's annual return distribution is fully described by (m_p, sigma_p), and
correlations enter only through sigma_p. It is also why the Monte Carlo needs
only 1-D draws.

If weights are ever allowed to drift between rebalances, this collapse fails and
both paths need rework.
"""

import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, List, Sequence, Tuple

import numpy as np

from app.engine.contracts import CapitalMarketAssumptions, PortfolioContext
from app.engine.scenario.assumptions import covariance_inputs
from app.engine.scenario.concentration import (
    adjusted_volatility,
    concentration_factor,
)


class UnknownAssetClassError(KeyError):
    """
    Raised when a portfolio holds an asset class the assumption set cannot price.

    A distinct type so callers (TICKET-6) can surface this as a data-completeness
    problem on the run rather than crashing the analysis. Deliberately NOT
    defaulted to a zero return - that would silently understate risk.
    """


@dataclass(frozen=True)
class WealthProcess:
    """
    A calibrated annual-return process for one portfolio under one assumption set.

    All numeric fields are floats - this sits on the numeric side of the
    Decimal/float boundary. Money stays Decimal at the contract edges.
    """

    m_p: float                  # expected annual simple return, fraction
    sigma_p: float              # annual volatility BEFORE the concentration premium
    sigma_adj: float            # annual volatility AFTER the premium
    mu_log: float               # single-period lognormal location
    sigma_log: float            # single-period lognormal scale
    a: float                    # E[G]   = 1 + m_p
    b: float                    # E[G^2] = a^2 + sigma_adj^2
    concentration: Decimal      # the concentration score in [0, 1]
    assumption_set_id: str
    assumption_version: int

    # --- construction ---------------------------------------------------------

    @classmethod
    def from_weights(
        cls,
        weights: Dict[str, float],
        assumptions: CapitalMarketAssumptions,
        concentration: Decimal = Decimal("0"),
    ) -> "WealthProcess":
        """
        Calibrate from an asset-class weight map (fractions summing to ~1).

        Steps 1 -> 3 of the model spec: portfolio moments, concentration premium,
        lognormal calibration.
        """
        asset_classes: Sequence[str] = sorted(weights.keys())
        if not asset_classes:
            raise ValueError("Cannot calibrate a wealth process with no asset classes.")

        try:
            mu, cov = covariance_inputs(assumptions, asset_classes)
        except KeyError as exc:
            raise UnknownAssetClassError(str(exc)) from exc

        w = np.array([weights[ac] for ac in asset_classes], dtype=np.float64)

        # 1. Portfolio moments
        m_p = float(w @ mu)
        var_p = float(w @ cov @ w)
        sigma_p = math.sqrt(max(var_p, 0.0))

        # 2. Concentration premium
        sigma_adj = adjusted_volatility(sigma_p, concentration, assumptions.concentration_k)

        # 3. Lognormal calibration, moment-matched to (E[G], SD[G]) = (a, sigma_adj)
        a = 1.0 + m_p
        if a <= 0.0:
            raise ValueError(
                f"Expected gross annual return must be positive; got {a:.4f}. "
                "Check the assumption set."
            )

        sigma_log_sq = math.log1p((sigma_adj * sigma_adj) / (a * a))
        sigma_log = math.sqrt(max(sigma_log_sq, 0.0))
        mu_log = math.log(a) - 0.5 * sigma_log_sq

        return cls(
            m_p=m_p,
            sigma_p=sigma_p,
            sigma_adj=sigma_adj,
            mu_log=mu_log,
            sigma_log=sigma_log,
            a=a,
            b=a * a + sigma_adj * sigma_adj,
            concentration=concentration,
            assumption_set_id=assumptions.assumption_set_id,
            assumption_version=assumptions.version,
        )

    @classmethod
    def from_portfolio(
        cls,
        portfolio: PortfolioContext,
        assumptions: CapitalMarketAssumptions,
        max_sector_pct: Decimal,
        max_single_pct: Decimal,
    ) -> "WealthProcess":
        """
        Calibrate directly from a normalised PortfolioContext.

        Requires MetricsAggregator.calculate_aggregates() to have been run - the
        asset-class and sector weights are read, never recomputed.
        """
        weights = asset_class_weights(portfolio)
        concentration = concentration_factor(portfolio, max_sector_pct, max_single_pct)
        return cls.from_weights(weights, assumptions, concentration)

    # --- terminal wealth moments ---------------------------------------------

    def terminal_moments(
        self,
        initial_wealth: float,
        contributions: Sequence[float],
    ) -> Tuple[float, float]:
        """
        EXACT mean and variance of terminal wealth (step 4 of the model spec).

            W_T = W_0 * PROD(t=1..T) G_t  +  SUM(j=1..T) C_j * PROD(t=j+1..T) G_t

        With a = E[G] and b = E[G^2], and coefficients c_0 = W_0, c_j = C_j:

            E[W_T]  = SUM_i c_i * a^(T-i)
            E[W_T^2]= SUM_i c_i^2 * b^(T-i)
                      + 2 * SUM_(i<j) c_i * c_j * a^(j-i) * b^(T-j)

        Derivation of the cross term: for i < j, P_(i,T) = P_(i,j) * P_(j,T) and
        the two factors are independent, so
            E[P_(i,T) * P_(j,T)] = E[P_(i,j)] * E[P_(j,T)^2] = a^(j-i) * b^(T-j).

        Contributions are applied at the END of each year, so C_T compounds for
        zero years. These moments are exact, not approximations - the lognormal
        approximation happens later, in projection.py.

        The double sum is O(T^2). With T <= ~40 that is trivially fast, and the
        readable form is far easier to verify than a clever recursion.
        """
        T = len(contributions)
        # c[i] is the cash injected at time i; c[0] is the opening balance.
        c: List[float] = [float(initial_wealth)] + [float(x) for x in contributions]

        if T == 0:
            return c[0], 0.0

        # E[W_T]
        mean = 0.0
        for i in range(T + 1):
            mean += c[i] * (self.a ** (T - i))

        # E[W_T^2]
        second = 0.0
        for i in range(T + 1):
            if c[i] == 0.0:
                continue
            second += c[i] * c[i] * (self.b ** (T - i))
            for j in range(i + 1, T + 1):
                if c[j] == 0.0:
                    continue
                second += 2.0 * c[i] * c[j] * (self.a ** (j - i)) * (self.b ** (T - j))

        variance = second - mean * mean
        return mean, max(variance, 0.0)


def asset_class_weights(portfolio: PortfolioContext) -> Dict[str, float]:
    """
    Asset-class weights as fractions summing to 1.0.

    Reads the pre-computed aggregation from MetricsAggregator (percentage points)
    and normalises it.

    Cash handling: if the holding-derived weights leave a residual (they sum to
    less than 100pp) and the context carries a separate cash_balance, the gap is
    attributed to cash. Filling only the GAP means neither convention - cash as a
    holding, or cash as a standalone balance - can double-count it.
    """
    if not portfolio.weights_by_asset_class:
        return {}

    weights = {ac: float(w) / 100.0 for ac, w in portfolio.weights_by_asset_class.items()}
    total = sum(weights.values())

    residual = 1.0 - total
    if residual > 1e-9 and portfolio.cash_balance > Decimal("0"):
        weights["cash"] = weights.get("cash", 0.0) + residual
        total = sum(weights.values())

    if total <= 0.0:
        return {}

    # Renormalise so rounding in the aggregator cannot bias the projection.
    return {ac: w / total for ac, w in weights.items()}
