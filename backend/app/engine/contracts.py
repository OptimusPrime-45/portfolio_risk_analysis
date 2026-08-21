from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple
from datetime import date
from enum import Enum

# --- Enums (Often kept in app/core/constants.py, but defined here for context) ---

class InsightType(str, Enum):
    RISK = "risk"
    OPPORTUNITY = "opportunity"

class DimensionType(str, Enum):
    INSTRUMENT = "instrument"
    SECTOR = "sector"
    ASSET_CLASS = "asset_class"
    CASH = "cash"
    PORTFOLIO = "portfolio"
    FUND_PAIR = "fund_pair"

class ThresholdOperator(str, Enum):
    GREATER_THAN = ">"
    LESS_THAN = "<"
    OUTSIDE_BAND = "outside_band"

# --- Context Contracts ---

@dataclass(frozen=True)
class InvestorContext:
    """Read-only investor profile data used for configuration and logic routing."""
    investor_id: str
    risk_category: str  # e.g., conservative, moderate, aggressive
    segment: str        # e.g., mass, affluent, HNI
    age_band: Optional[str] = None
    investment_objective: Optional[str] = None
    model_portfolio_id: Optional[str] = None

@dataclass
class HoldingContext:
    """Normalised single holding data."""
    holding_id: str
    instrument_id: str
    instrument_name: str
    asset_class: str
    sector: Optional[str]
    current_value: Decimal
    invested_value: Decimal
    weight_pct: Decimal  # e.g., 15.5 for 15.5%
    absolute_return_pct: Optional[Decimal] = None
    is_unmapped: bool = False

@dataclass
class PortfolioContext:
    """The normalized portfolio state passed to every rule."""
    portfolio_id: str
    snapshot_id: str
    as_of_date: date
    total_current_value: Decimal
    total_invested_value: Decimal
    cash_balance: Decimal
    holdings: List[HoldingContext]
    
    # Pre-calculated aggregations (metrics) to avoid recalculating in every rule
    weights_by_asset_class: Dict[str, Decimal] = field(default_factory=dict)
    weights_by_sector: Dict[str, Decimal] = field(default_factory=dict)
    
    # Fund look-through mapping: fund_instrument_id -> List of underlying_instrument_id
    fund_holdings: Dict[str, List[str]] = field(default_factory=dict)
    
    @property
    def total_unrealised_gain(self) -> Decimal:
        return self.total_current_value - self.total_invested_value

@dataclass(frozen=True)
class ResolvedConfig:
    """The final, merged parameters for a specific rule after scope precedence is applied."""
    rule_code: str
    params: Dict[str, Any]  # e.g., {"max_sector_pct": Decimal("30.0")}
    priority_weight: int    # default 1-10
    min_opportunity_amount: Optional[Decimal] = None
    config_fingerprint: str = "" # SHA-256 hash of the resolved set
    source_scope: str = "global"       # e.g., "risk_category:moderate" or "investor:1234"
    rule_config_id: Optional[str] = None # DB ID of the highest-precedence RuleConfig applied

# --- Output Contracts ---

@dataclass
class ContributingHolding:
    """Used for explainability to show exactly which holdings caused the rule to fire."""
    holding_id: str
    name: str
    value: Decimal
    weight_pct: Decimal

@dataclass
class RuleFinding:
    """The standardized output emitted by any rule in the registry."""
    rule_code: str
    insight_type: InsightType
    dimension: DimensionType
    dimension_value: str  # e.g., "Financial Services" or "HDFC Bank"
    
    observed_value: Decimal
    observed_unit: str    # "pct", "amount", "count"
    
    threshold_value: Decimal
    threshold_operator: ThresholdOperator
    
    breach_magnitude: Decimal
    affected_amount: Decimal
    
    contributing_holdings: List[ContributingHolding]
    
    # The raw evidence dictionary used for explainability templates
    evidence: Dict[str, Any] = field(default_factory=dict)


# --- Goal / Scenario Contracts (TICKET-1) ---


@dataclass(frozen=True)
class GoalContext:
    """
    Read-only representation of what an investor is trying to achieve.

    All monetary values are Decimal and NOMINAL - inflation is deliberately not
    modelled in the MVP (the advisor sets a nominal target).
    """
    goal_id: str
    investor_id: str
    goal_type: str                  # retirement | house | education | wealth
    target_amount: Decimal          # nominal rupee target
    target_date: date
    horizon_years: int              # whole years from as_of_date to target_date
    annual_contribution: Decimal = Decimal("0")  # applied at END of each year
    priority: int = 1               # 1 = primary; MVP ranks on the primary goal only


@dataclass(frozen=True)
class CapitalMarketAssumptions:
    """
    Admin-governed, versioned inputs the scenario engine reasons from.

    Every projection carries the id/version of the set that produced it, so any
    number on screen can be traced back to the assumptions behind it.

    expected_returns / volatilities are keyed by asset class and expressed as
    PERCENTAGE POINTS (e.g. Decimal("11.0") == 11% p.a.), consistent with the
    threshold convention used throughout the rules engine (Readme S16).
    correlations is keyed by an (asset_class_a, asset_class_b) tuple.
    """
    assumption_set_id: str
    version: int
    expected_returns: Dict[str, Decimal]
    volatilities: Dict[str, Decimal]
    correlations: Dict[Tuple[str, str], Decimal]
    concentration_k: Decimal = Decimal("0.5")

    def correlation(self, a: str, b: str) -> Decimal:
        """
        Order-insensitive correlation lookup.

        Stored one direction, readable both ways; a missing pair is an explicit
        error rather than a silent zero, because a silent zero would understate
        portfolio risk - the worst possible direction to be wrong in.
        """
        if a == b:
            return Decimal("1")
        if (a, b) in self.correlations:
            return self.correlations[(a, b)]
        if (b, a) in self.correlations:
            return self.correlations[(b, a)]
        raise KeyError(
            f"No correlation defined for asset class pair ('{a}', '{b}') in "
            f"assumption set {self.assumption_set_id} v{self.version}."
        )


@dataclass(frozen=True)
class MoveLeg:
    """One side of a candidate move: money leaving or entering a position."""
    holding_id: str
    name: str
    asset_class: str
    amount: Decimal                 # always positive; direction is implied by the list it sits in
    sector: Optional[str] = None


@dataclass(frozen=True)
class CandidateMove:
    """
    A concrete, priceable action derived from a rule finding.

    Rules find the PROBLEM; the model portfolio defines the DESTINATION. A
    finding says "financials are 42%, Rs.2.4L excess" but says nothing about
    where that money goes - and the destination entirely determines the change
    in goal probability.

    Two families:
      * intra-class  - sell the concentrated position, buy other holdings in the
                       SAME asset class. Asset-class weights are unchanged, so
                       the effect comes purely from reduced concentration.
      * cross-class  - sell from one asset class, buy into classes that are
                       underweight against the model. Asset-class weights change.
    """
    move_id: str
    source_rule_code: str
    dimension: DimensionType
    dimension_value: str
    amount: Decimal
    sells: List[MoveLeg]
    buys: List[MoveLeg]
    kind: str                       # "intra_class" | "cross_class"
    rationale: str


@dataclass
class MovePricing:
    """
    What a candidate move is worth, and whether it may be recommended at all.

    `eligible` is NOT a function of delta_probability. A mean-preserving
    INCREASE in volatility raises P(goal) whenever the target sits above the
    median outcome - i.e. for exactly the clients who are furthest behind. Left
    unguarded, ranking on raw delta-P would recommend MORE concentration to the
    people who can least afford it. So a move that raises volatility is never
    eligible, however good its delta looks.
    """
    move: CandidateMove
    probability_before: Decimal
    probability_after: Decimal
    delta_probability: Decimal
    volatility_before: Decimal
    volatility_after: Decimal
    concentration_before: Decimal
    concentration_after: Decimal
    eligible: bool
    ineligible_reason: Optional[str] = None


@dataclass
class GoalProjection:
    """
    The scenario engine's output for one (portfolio, goal, assumption set).

    probability is a fraction in [0, 1] quantised to 4dp; the wealth percentiles
    are rupee amounts quantised to 2dp.
    """
    probability: Decimal
    median: Decimal
    p5: Decimal
    p95: Decimal
    method: str                     # "analytic" | "monte_carlo"
    seed: int
    assumption_set_id: str
    n_paths: Optional[int] = None   # None for the analytic path
    expected_terminal_wealth: Optional[Decimal] = None