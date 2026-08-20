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
    error_message: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class AnalysisRunDetailResponse(BaseModel):
    run: AnalysisRunResponse
    metrics: List[PortfolioMetricResponse] = Field(default_factory=list)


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
