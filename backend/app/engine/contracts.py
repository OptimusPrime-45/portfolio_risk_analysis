from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Dict, List, Optional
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