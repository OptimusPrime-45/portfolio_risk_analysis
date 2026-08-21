"""
Schemas for model portfolio mapping and allocation fit.

Mirrors app/services/model_portfolio_mapping_service.py outputs.
Uses the project's existing schema naming conventions.
"""

import uuid
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


# ---------------------------------------------------------------------------
# Shared model-portfolio summary (read-only projection of ModelPortfolio)
# ---------------------------------------------------------------------------

class ModelPortfolioSummary(BaseModel):
    """
    Minimal model-portfolio projection for embedding in mapping responses.
    Not a full admin response — only what the advisor needs at a glance.
    """
    id: uuid.UUID
    name: str
    risk_category: str
    description: Optional[str] = None
    version: int
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Recommendation
# ---------------------------------------------------------------------------

class MappingReasoningInputs(BaseModel):
    """
    The investor attributes that drove the recommendation.
    Included so the advisor can see the exact values used — not a black box.
    """
    risk_category: str
    investment_objective: Optional[str] = None
    investment_horizon_years: Optional[int] = None
    segment: Optional[str] = None


class MappingRecommendationResponse(BaseModel):
    """
    GET /investors/{id}/model-portfolio/recommendation

    The recommended model portfolio for this investor, plus a structured
    explanation of why it was chosen.  Read-only — does not persist anything.

    `cannot_determine` is True when the available investor attributes do not
    map unambiguously to any active model portfolio.  The advisor must then
    select one manually.  A partial or guessed recommendation is worse than
    an honest "we cannot determine this".
    """
    investor_id: uuid.UUID

    #: The model portfolio we recommend, or None when cannot_determine is True.
    recommended_model: Optional[ModelPortfolioSummary] = None

    #: The exact attributes used to derive the recommendation.
    reasoning_inputs: MappingReasoningInputs

    #: Human-readable explanation — uses actual investor values, never hardcoded.
    reason_text: str

    #: True when no model can be determined from available data.
    cannot_determine: bool = False

    #: The investor's currently assigned model portfolio id, if any.
    current_model_portfolio_id: Optional[uuid.UUID] = None

    #: Whether the recommended model differs from the current assignment.
    #: Null when cannot_determine is True or no recommendation exists.
    differs_from_current: Optional[bool] = None


# ---------------------------------------------------------------------------
# Allocation fit
# ---------------------------------------------------------------------------

class AllocationFitLineItem(BaseModel):
    """
    One asset-class row in the allocation fit comparison.

    `status` is one of: within_band | above_band | below_band
    A "within_band" row is not a breach; it means the current allocation is
    inside the model's [min_pct, max_pct] range.

    Deviation is always from target_pct (the model's ideal centre), not from
    the edge of the band.  This matches PS-03 convention where deviation is
    measured against the configured target, not a boundary.
    """
    asset_class: str

    # Current portfolio allocation (from latest PortfolioMetric)
    current_pct: Decimal = Field(decimal_places=2)

    # Model allocation bands (from ModelAllocation)
    min_pct: Decimal = Field(decimal_places=2)
    target_pct: Decimal = Field(decimal_places=2)
    max_pct: Decimal = Field(decimal_places=2)

    #: Signed: positive = above target, negative = below target.
    deviation_from_target_pp: Decimal = Field(decimal_places=2)

    #: within_band | above_band | below_band
    status: str

    #: Neutral advisor-facing explanation for this row.
    explanation_text: str


class FitSummary(BaseModel):
    """Aggregate fit status across all model allocations."""
    #: overall: within_band | needs_review
    status: str
    mismatch_count: int = 0
    within_count: int = 0
    total_allocations: int = 0


class AllocationFitResponse(BaseModel):
    """
    GET /investors/{id}/model-portfolio/fit

    Current portfolio vs model allocation bands.

    Uses the investor's currently assigned model portfolio (falls back to
    the recommended one when none is assigned yet).

    Allocation figures come from the latest PortfolioMetric rows written by
    the existing analysis engine — no second allocation algorithm is added.
    """
    investor_id: uuid.UUID

    #: The model used for comparison (assigned or recommended).
    model_portfolio: ModelPortfolioSummary

    #: The portfolio snapshot the metrics came from.
    portfolio_snapshot_id: Optional[uuid.UUID] = None

    fit_summary: FitSummary
    allocations: List[AllocationFitLineItem] = Field(default_factory=list)

    #: One-sentence overall summary advisors can read at a glance.
    summary_text: str


# ---------------------------------------------------------------------------
# Assignment request
# ---------------------------------------------------------------------------

class ModelPortfolioAssignRequest(BaseModel):
    """
    PUT /investors/{id}/model-portfolio

    Explicitly assign a model portfolio to an investor.
    Triggers re-analysis via the existing investor_service.update_investor path.
    """
    model_portfolio_id: uuid.UUID = Field(
        ...,
        description="ID of the active ModelPortfolio to assign.",
    )
