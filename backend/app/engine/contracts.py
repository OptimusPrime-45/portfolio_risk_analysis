"""Pure data contracts for the intelligence engine.

Nothing in ``app/engine`` may import SQLAlchemy, FastAPI or touch I/O. Services
translate ORM rows into these dataclasses on the way in, and translate
``EngineResult`` back into ORM rows on the way out. That keeps every rule unit
testable and makes the what-if simulator a matter of mutating a context.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.core.constants import (
    AssetClass,
    Dimension,
    InsightType,
    InstrumentType,
    ObservedUnit,
    Operator,
    RiskCategory,
    Segment,
    Severity,
)

# Money and ratios stay in Decimal end to end; floats would make the
# "correct to the rupee" acceptance test flaky.
Money = Decimal
Pct = Decimal

ZERO = Decimal("0")


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class InstrumentRef:
    """The slice of instrument master data a rule is allowed to see."""

    id: UUID | str
    name: str
    instrument_type: InstrumentType
    asset_class: AssetClass
    isin: str | None = None
    sub_category: str | None = None
    sector: str | None = None
    industry: str | None = None
    amc_or_issuer: str | None = None
    benchmark_name: str | None = None
    is_unmapped: bool = False


@dataclass
class HoldingRow:
    """One normalised holding. Derived fields are filled by the normaliser."""

    id: UUID | str
    instrument: InstrumentRef
    units: Decimal
    current_price: Decimal
    current_value: Money
    invested_value: Money = ZERO
    avg_cost_price: Decimal | None = None
    price_date: date | None = None
    holding_since: date | None = None
    folio_number: str | None = None
    # Derived by the normaliser:
    unrealised_gain: Money = ZERO
    absolute_return_pct: Pct = ZERO
    weight_pct: Pct = ZERO
    # Per-holding taxonomy overrides recorded at ingestion:
    asset_class_override: str | None = None
    sector_override: str | None = None

    @property
    def asset_class(self) -> str:
        return self.asset_class_override or self.instrument.asset_class.value

    @property
    def sector(self) -> str:
        return self.sector_override or self.instrument.sector or "Unclassified"

    @property
    def amc(self) -> str:
        return self.instrument.amc_or_issuer or "Unclassified"

    @property
    def sub_category(self) -> str:
        return self.instrument.sub_category or "Unclassified"

    def holding_period_days(self, as_of: date | None = None) -> int | None:
        if self.holding_since is None:
            return None
        return ((as_of or date.today()) - self.holding_since).days


@dataclass(frozen=True)
class FundConstituent:
    """A look-through row: what a fund holds underneath."""

    fund_instrument_id: UUID | str
    underlying_name: str
    weight_pct: Pct
    underlying_isin: str | None = None
    underlying_instrument_id: UUID | str | None = None
    sector: str | None = None


@dataclass(frozen=True)
class AllocationBand:
    """One asset-class band from the model portfolio assigned to an investor."""

    asset_class: AssetClass
    min_pct: Pct
    target_pct: Pct
    max_pct: Pct


@dataclass(frozen=True)
class ModelPortfolioRef:
    id: UUID | str
    name: str
    risk_category: RiskCategory
    version: int
    bands: tuple[AllocationBand, ...] = ()

    def band_for(self, asset_class: str) -> AllocationBand | None:
        for b in self.bands:
            if b.asset_class.value == asset_class:
                return b
        return None


@dataclass(frozen=True)
class InvestorContext:
    """Who the portfolio belongs to. Drives config scope resolution."""

    id: UUID | str
    full_name: str
    risk_category: RiskCategory
    segment: Segment
    advisor_id: UUID | str
    client_code: str = ""
    age_band: str | None = None
    investment_objective: str | None = None
    investment_horizon_years: int | None = None
    model_portfolio: ModelPortfolioRef | None = None


@dataclass
class MetricSlice:
    """One aggregated dimension row, persisted to ``portfolio_metrics``."""

    dimension_type: str
    dimension_value: str
    invested_value: Money
    current_value: Money
    weight_pct: Pct
    holdings_count: int


@dataclass
class DataQualityFlags:
    """Guardrails from README section 17, surfaced on the run and in the UI."""

    unmapped_instrument_count: int = 0
    missing_cost_basis_count: int = 0
    stale_price_count: int = 0
    duplicate_rows_aggregated: int = 0
    zero_value_portfolio: bool = False
    # Appended for the "Unclassified is data quality, not an insight" guardrail:
    # dimension-iterating rules skip the Unclassified bucket, so its size has to
    # surface here instead, as the count banner README section 17 asks for.
    unclassified_holdings_count: int = 0
    unclassified_sector_value: Money = ZERO
    unclassified_sector_pct: Pct = ZERO
    unclassified_amc_value: Money = ZERO
    unclassified_amc_pct: Pct = ZERO
    unclassified_asset_class_value: Money = ZERO
    unclassified_asset_class_pct: Pct = ZERO

    @property
    def has_issues(self) -> bool:
        return (
            self.unmapped_instrument_count > 0
            or self.missing_cost_basis_count > 0
            or self.stale_price_count > 0
            or self.zero_value_portfolio
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "unmapped_instrument_count": self.unmapped_instrument_count,
            "missing_cost_basis_count": self.missing_cost_basis_count,
            "stale_price_count": self.stale_price_count,
            "duplicate_rows_aggregated": self.duplicate_rows_aggregated,
            "zero_value_portfolio": self.zero_value_portfolio,
            "unclassified_holdings_count": self.unclassified_holdings_count,
            "unclassified_sector_value": self.unclassified_sector_value,
            "unclassified_sector_pct": self.unclassified_sector_pct,
            "unclassified_amc_value": self.unclassified_amc_value,
            "unclassified_amc_pct": self.unclassified_amc_pct,
            "unclassified_asset_class_value": self.unclassified_asset_class_value,
            "unclassified_asset_class_pct": self.unclassified_asset_class_pct,
        }


@dataclass
class PortfolioContext:
    """Everything a rule may read about one snapshot. Pure data, no session."""

    snapshot_id: UUID | str
    portfolio_id: UUID | str
    as_of_date: date
    holdings: list[HoldingRow] = field(default_factory=list)
    cash_balance: Money = ZERO
    total_invested_value: Money = ZERO
    total_current_value: Money = ZERO
    total_unrealised_gain: Money = ZERO
    #: dimension_type -> dimension_value -> slice, built by the aggregator.
    metrics: dict[str, dict[str, MetricSlice]] = field(default_factory=dict)
    fund_constituents: list[FundConstituent] = field(default_factory=list)
    data_quality: DataQualityFlags = field(default_factory=DataQualityFlags)

    # -- convenience accessors used by rules -------------------------------
    def slices(self, dimension_type: str) -> dict[str, MetricSlice]:
        return self.metrics.get(dimension_type, {})

    def weight_of(self, dimension_type: str, dimension_value: str) -> Pct:
        s = self.slices(dimension_type).get(dimension_value)
        return s.weight_pct if s else ZERO

    def value_of(self, dimension_type: str, dimension_value: str) -> Money:
        s = self.slices(dimension_type).get(dimension_value)
        return s.current_value if s else ZERO

    def holdings_in(self, dimension_type: str, dimension_value: str) -> list[HoldingRow]:
        getter = {
            "sector": lambda h: h.sector,
            "asset_class": lambda h: h.asset_class,
            "amc": lambda h: h.amc,
            "sub_category": lambda h: h.sub_category,
            "instrument": lambda h: h.instrument.name,
        }.get(dimension_type)
        if getter is None:
            return []
        return [h for h in self.holdings if getter(h) == dimension_value]

    @property
    def is_analysable(self) -> bool:
        """Percentage rules divide by portfolio value, so zero value is fatal."""
        return self.total_current_value > ZERO


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ResolvedConfig:
    """The effective settings for one rule after scope precedence merging."""

    rule_code: str
    params: dict[str, Any]
    priority_weight: int
    min_opportunity_amount: Money
    is_enabled: bool = True
    #: Where each param key came from, e.g. {"max_sector_pct": "risk_category:moderate"}
    param_sources: dict[str, str] = field(default_factory=dict)
    #: The winning rule_config row, so an insight can cite the config that fired it.
    rule_config_id: UUID | str | None = None
    rule_definition_id: UUID | str | None = None
    config_version: int = 1
    #: Most specific scope that contributed anything, e.g. "risk_category:moderate"
    source_scope: str = "global"

    def get(self, key: str, default: Any = None) -> Any:
        return self.params.get(key, default)

    def decimal(self, key: str, default: Any = None) -> Decimal:
        raw = self.params.get(key, default)
        return Decimal(str(raw)) if raw is not None else ZERO

    def source_of(self, key: str) -> str:
        return self.param_sources.get(key, self.source_scope)


@dataclass(frozen=True)
class SeverityBandDef:
    name: Severity
    min_score: Decimal
    max_score: Decimal
    health_deduction: Decimal
    colour_token: str
    sort_order: int = 0


@dataclass(frozen=True)
class ScoringSettings:
    """Admin-tunable weights behind priority_score and the health score."""

    weight_breach: Decimal = Decimal("0.40")
    weight_amount: Decimal = Decimal("0.40")
    weight_rule: Decimal = Decimal("0.20")
    amount_normalisation_cap: Money = Decimal("1000000")
    max_rule_priority_weight: int = 10
    health_formula_version: str = "v1"
    bands: tuple[SeverityBandDef, ...] = ()


@dataclass(frozen=True)
class EngineConfig:
    """The full resolved config set handed to one pipeline run."""

    rules: dict[str, ResolvedConfig]
    scoring: ScoringSettings
    fingerprint: str = ""


# ---------------------------------------------------------------------------
# Outputs
# ---------------------------------------------------------------------------
@dataclass
class ContributingHolding:
    holding_id: UUID | str
    name: str
    value: Money
    weight_pct: Pct


@dataclass
class RuleFinding:
    """What a rule returns, before scoring, explanation or persistence."""

    rule_code: str
    insight_type: InsightType
    dimension: Dimension
    dimension_value: str
    observed_value: Decimal
    observed_unit: ObservedUnit
    threshold_value: Decimal
    threshold_operator: Operator
    breach_magnitude: Decimal
    affected_amount: Money
    title: str = ""
    observed_amount: Money = ZERO
    threshold_source_scope: str = "global"
    contributing_holdings: list[ContributingHolding] = field(default_factory=list)
    #: Rule-specific extras merged into evidence_json (band edges, HHI, ...).
    evidence: dict[str, Any] = field(default_factory=dict)
    #: Values fed to the explanation and action templates.
    template_values: dict[str, Any] = field(default_factory=dict)
    #: Set when the finding fell under min_opportunity_amount. Kept for the
    #: "why did this not fire" run log rather than dropped silently.
    suppressed: bool = False
    suppression_reason: str | None = None


@dataclass
class ScoredFinding:
    """A finding after the prioritiser and the explainer have run."""

    finding: RuleFinding
    priority_score: Decimal
    severity: Severity
    health_deduction: Decimal
    explanation_text: str
    suggested_action: str
    evidence_json: dict[str, Any]
    fingerprint: str
    rule_config_id: UUID | str | None = None
    rule_definition_id: UUID | str | None = None

    # Flat accessors keep the persistence layer readable.
    @property
    def rule_code(self) -> str:
        return self.finding.rule_code

    @property
    def insight_type(self) -> InsightType:
        return self.finding.insight_type

    @property
    def affected_amount(self) -> Money:
        return self.finding.affected_amount


@dataclass
class HealthScoreBreakdown:
    """Explainable health score: the number plus what took points off it."""

    score: Decimal
    total_deduction: Decimal
    #: [{"rule_code": ..., "severity": ..., "deduction": ..., "label": ...}]
    components: list[dict[str, Any]] = field(default_factory=list)
    formula_version: str = "v1"


@dataclass
class EngineResult:
    """Everything one pipeline run produced, ready for persistence."""

    snapshot_id: UUID | str
    config_fingerprint: str
    scored: list[ScoredFinding] = field(default_factory=list)
    suppressed: list[RuleFinding] = field(default_factory=list)
    metrics: list[MetricSlice] = field(default_factory=list)
    health: HealthScoreBreakdown | None = None
    total_amount_at_risk: Money = ZERO
    total_opportunity_amount: Money = ZERO
    data_quality: DataQualityFlags = field(default_factory=DataQualityFlags)
    rule_errors: dict[str, str] = field(default_factory=dict)
    duration_ms: int = 0
    computed_at: datetime | None = None

    @property
    def insights_count(self) -> int:
        return len(self.scored)
