import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class PortfolioMetricResponse(BaseModel):
    id: uuid.UUID
    dimension_type: str
    dimension_value: str
    invested_value: Decimal
    current_value: Decimal
    weight_pct: Decimal
    holdings_count: int

    model_config = {"from_attributes": True}


class AnalysisRunResponse(BaseModel):
    id: uuid.UUID
    portfolio_id: uuid.UUID
    snapshot_id: uuid.UUID
    batch_run_id: Optional[uuid.UUID] = None
    triggered_by: uuid.UUID
    trigger_type: str
    config_fingerprint: str
    status: str
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    duration_ms: Optional[int] = None
    insights_count: int = 0
    total_amount_at_risk: Decimal = Decimal("0.00")
    total_opportunity_amount: Decimal = Decimal("0.00")
    health_score: Optional[Decimal] = None
    # Why the goal pass produced no probability, when it produced none.
    projection_status: Optional[str] = None
    projection_note: Optional[str] = None
    error_message: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class CandidatePricingResponse(BaseModel):
    """
    A priced candidate action.

    `is_eligible` is decided by RISK, not by delta_probability: a move that
    raises portfolio volatility is refused however good its delta looks, because
    for a client behind their goal added risk raises P(goal). The UI should show
    ineligible_reason rather than hiding the move.
    """
    id: uuid.UUID
    rule_code: str
    dimension: str
    dimension_value: str
    move_kind: str
    amount: Decimal
    probability_before: Decimal
    probability_after: Decimal
    delta_probability: Decimal
    volatility_before: Decimal
    volatility_after: Decimal
    concentration_before: Decimal
    concentration_after: Decimal
    is_eligible: bool
    ineligible_reason: Optional[str] = None
    rationale: Optional[str] = None
    move_json: Dict[str, Any] = Field(default_factory=dict)
    rank: int
    insight_id: Optional[uuid.UUID] = None

    model_config = {"from_attributes": True}


class GoalProjectionResponse(BaseModel):
    """
    Goal probability with the distribution around it.

    Always carries the assumption set and version that produced it - a
    probability with no traceable source is not explainable, and explainability
    is the product's entire claim (PRD M2).
    """
    id: uuid.UUID
    goal_id: uuid.UUID
    investor_id: uuid.UUID
    assumption_set_id: Optional[uuid.UUID] = None
    assumption_set_version: Optional[int] = None
    probability: Decimal
    median_wealth: Decimal
    p5_wealth: Decimal
    p95_wealth: Decimal
    expected_terminal_wealth: Optional[Decimal] = None
    method: str
    seed: int
    n_paths: Optional[int] = None
    horizon_years: int
    target_amount: Decimal
    annual_contribution: Decimal
    candidates: List[CandidatePricingResponse] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class AnalysisRunDetailResponse(BaseModel):
    run: AnalysisRunResponse
    metrics: List[PortfolioMetricResponse] = Field(default_factory=list)
    # None when the run produced no projection; run.projection_status says why.
    projection: Optional[GoalProjectionResponse] = None


class InsightSummaryItem(BaseModel):
    id: uuid.UUID
    insight_fingerprint: str
    rule_code: str
    title: str
    dimension: str
    dimension_value: str
    severity: str
    priority_score: Decimal
    affected_amount: Decimal
    status: str

    model_config = {"from_attributes": True}


class AnalysisCompareResponse(BaseModel):
    base_run_id: uuid.UUID
    target_run_id: uuid.UUID
    
    health_score_before: Optional[Decimal] = None
    health_score_after: Optional[Decimal] = None
    health_score_delta: Optional[Decimal] = None
    
    total_amount_at_risk_before: Decimal = Decimal("0.00")
    total_amount_at_risk_after: Decimal = Decimal("0.00")
    total_amount_at_risk_delta: Decimal = Decimal("0.00")
    
    total_opportunity_amount_before: Decimal = Decimal("0.00")
    total_opportunity_amount_after: Decimal = Decimal("0.00")
    total_opportunity_amount_delta: Decimal = Decimal("0.00")
    
    severity_counts_before: Dict[str, int] = Field(default_factory=dict)
    severity_counts_after: Dict[str, int] = Field(default_factory=dict)
    
    resolved_insights: List[InsightSummaryItem] = Field(default_factory=list)
    new_insights: List[InsightSummaryItem] = Field(default_factory=list)
    persisting_insights: List[InsightSummaryItem] = Field(default_factory=list)
    
    config_fingerprint_before: str
    config_fingerprint_after: str
    config_fingerprint_changed: bool
