"""
Analytic goal projection - the fast path used to rank a whole book.

APPROXIMATION, STATED HONESTLY
------------------------------
With ongoing contributions, terminal wealth is a SUM of lognormals, which has no
closed form. So this path fits a lognormal to the EXACT mean and variance from
WealthProcess.terminal_moments() and evaluates that.

  * With no contributions the fit is EXACT - a product of lognormals is itself
    lognormal - and test_analytic_exact_when_no_contributions asserts it.
  * With contributions it is a moment-matched approximation, and spike S2
    measures the error against Monte Carlo rather than assuming it away.

An earlier version of the architecture claimed this path was the exact closed
form of the simulated process. It is not, once contributions exist. Saying so is
cheaper than being caught by it.
"""

import math
from decimal import ROUND_HALF_UP, Decimal
from typing import Sequence, Tuple

from app.engine.contracts import GoalProjection
from app.engine.scenario.process import WealthProcess


_PROBABILITY_QUANT = Decimal("0.0001")
_MONEY_QUANT = Decimal("0.01")

# math.exp overflows around 709; clamp below that and saturate instead of raising.
_MAX_EXP = 700.0


def norm_cdf(x: float) -> float:
    """Standard normal CDF via erf - avoids taking on scipy for one function."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def norm_ppf(q: float) -> float:
    """
    Inverse standard normal CDF (Acklam's rational approximation, refined once
    with a Halley step using erf).

    math has no inverse normal, and the refinement takes the raw ~1e-9
    approximation to roughly machine precision, which matters because these
    values become the p5/p95 rupee figures an advisor reads.
    """
    if q <= 0.0:
        return -math.inf
    if q >= 1.0:
        return math.inf

    a = (-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00)
    b = (-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01)
    c = (-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00)
    d = (7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00)

    p_low = 0.02425
    p_high = 1.0 - p_low

    if q < p_low:
        t = math.sqrt(-2.0 * math.log(q))
        x = (((((c[0] * t + c[1]) * t + c[2]) * t + c[3]) * t + c[4]) * t + c[5]) / \
            ((((d[0] * t + d[1]) * t + d[2]) * t + d[3]) * t + 1.0)
    elif q <= p_high:
        t = q - 0.5
        r = t * t
        x = (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * t / \
            (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)
    else:
        t = math.sqrt(-2.0 * math.log(1.0 - q))
        x = -(((((c[0] * t + c[1]) * t + c[2]) * t + c[3]) * t + c[4]) * t + c[5]) / \
             ((((d[0] * t + d[1]) * t + d[2]) * t + d[3]) * t + 1.0)

    # One Halley refinement against the true CDF.
    e = norm_cdf(x) - q
    u = e * math.sqrt(2.0 * math.pi) * math.exp(x * x / 2.0)
    x = x - u / (1.0 + x * u / 2.0)
    return x


def _safe_exp(x: float) -> float:
    return math.exp(min(x, _MAX_EXP))


def lognormal_params(mean: float, variance: float) -> Tuple[float, float]:
    """
    Fit a lognormal to a given mean and variance (step 5 of the model spec).

        sigma^2 = ln(1 + Var / E^2)
        mu      = ln(E) - sigma^2 / 2
    """
    if mean <= 0.0:
        raise ValueError("Cannot fit a lognormal to a non-positive mean.")
    sigma_sq = math.log1p(variance / (mean * mean))
    sigma = math.sqrt(max(sigma_sq, 0.0))
    mu = math.log(mean) - 0.5 * sigma_sq
    return mu, sigma


def _q_money(x: float) -> Decimal:
    return Decimal(str(x)).quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP)


def _q_prob(x: float) -> Decimal:
    return Decimal(str(x)).quantize(_PROBABILITY_QUANT, rounding=ROUND_HALF_UP)


def _degenerate(
    wealth: float,
    target: float,
    process: WealthProcess,
    seed: int,
) -> GoalProjection:
    """Deterministic outcome - zero variance, or a portfolio with nothing in it."""
    achieved = 1.0 if wealth >= target else 0.0
    return GoalProjection(
        probability=_q_prob(achieved),
        median=_q_money(wealth),
        p5=_q_money(wealth),
        p95=_q_money(wealth),
        method="analytic",
        seed=seed,
        assumption_set_id=process.assumption_set_id,
        n_paths=None,
        expected_terminal_wealth=_q_money(wealth),
    )


def project_analytic(
    process: WealthProcess,
    initial_wealth: Decimal,
    contributions: Sequence[Decimal],
    target_amount: Decimal,
    seed: int = 0,
) -> GoalProjection:
    """
    Probability the goal is achieved, plus the p5 / median / p95 of terminal wealth.

    Args:
        process:        calibrated WealthProcess (shared with the MC path)
        initial_wealth: current portfolio value, Decimal rupees
        contributions:  one Decimal per year, applied at END of year
        target_amount:  nominal rupee target
        seed:           carried through for traceability; unused analytically

    Money crosses the Decimal -> float boundary here and crosses back on return.
    """
    w0 = float(initial_wealth)
    target = float(target_amount)
    contrib = [float(c) for c in contributions]

    mean, variance = process.terminal_moments(w0, contrib)

    # Guardrails before any logarithm.
    if mean <= 0.0:
        return _degenerate(0.0, target, process, seed)
    if variance <= 0.0:
        return _degenerate(mean, target, process, seed)
    if target <= 0.0:
        # A non-positive target is met by definition; still report the distribution.
        mu_w, sigma_w = lognormal_params(mean, variance)
        return GoalProjection(
            probability=Decimal("1.0000"),
            median=_q_money(_safe_exp(mu_w)),
            p5=_q_money(_safe_exp(mu_w + sigma_w * norm_ppf(0.05))),
            p95=_q_money(_safe_exp(mu_w + sigma_w * norm_ppf(0.95))),
            method="analytic",
            seed=seed,
            assumption_set_id=process.assumption_set_id,
            n_paths=None,
            expected_terminal_wealth=_q_money(mean),
        )

    mu_w, sigma_w = lognormal_params(mean, variance)

    # P(W_T >= K) = Phi((mu - ln K) / sigma)
    probability = norm_cdf((mu_w - math.log(target)) / sigma_w)

    return GoalProjection(
        probability=_q_prob(probability),
        median=_q_money(_safe_exp(mu_w)),
        p5=_q_money(_safe_exp(mu_w + sigma_w * norm_ppf(0.05))),
        p95=_q_money(_safe_exp(mu_w + sigma_w * norm_ppf(0.95))),
        method="analytic",
        seed=seed,
        assumption_set_id=process.assumption_set_id,
        n_paths=None,
        expected_terminal_wealth=_q_money(mean),
    )
