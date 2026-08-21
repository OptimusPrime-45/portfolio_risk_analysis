import uuid
from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field


class TriageActionResponse(BaseModel):
    """
    The single move to raise with this client, if there is a defensible one.

    Absent when nothing is eligible - which is a real answer, not a gap. A move
    that would raise portfolio volatility is never recommended, however good its
    probability change looks.
    """
    rule_code: str
    dimension: str
    dimension_value: str
    amount: Decimal
    delta_probability: Decimal
    probability_after: Decimal
    rationale: Optional[str] = None

    model_config = {"from_attributes": True}


class TriageQueueItem(BaseModel):
    """One client's row in the advisor's queue."""
    investor_id: uuid.UUID
    client_code: str
    full_name: str
    risk_category: str
    portfolio_value: Decimal

    # Ranked clients
    triage_score: Optional[Decimal] = None
    probability: Optional[Decimal] = None
    goal_risk: Optional[Decimal] = None
    recoverable: Optional[Decimal] = None
    value_at_stake: Optional[Decimal] = None

    goal_type: Optional[str] = None
    target_amount: Optional[Decimal] = None
    horizon_years: Optional[int] = None

    # Provenance - every probability must name the assumptions behind it (PRD M2)
    assumption_set_id: Optional[uuid.UUID] = None
    assumption_set_version: Optional[int] = None
    analysis_run_id: Optional[uuid.UUID] = None
    analysed_at: Optional[datetime] = None

    best_action: Optional[TriageActionResponse] = None
    open_insight_count: int = 0

    #: False when the client cannot be assessed. They are shown separately, not
    #: sorted to the bottom as if they were on track (PRD M6).
    is_ranked: bool = True
    unranked_reason: Optional[str] = None

    #: A plain-language explanation of why this client is at their position:
    #: derived from the highest-priority open insight on their latest run.
    #: Absent when the client has no open insights (e.g. goal projection risk
    #: with no threshold breach), or when they are not assessed at all.
    ranking_reason: Optional[str] = None


class TriageQueueResponse(BaseModel):
    """
    The book, ranked by recoverable goal risk.

    `unranked` is deliberately a separate list rather than a tail of `ranked`:
    "we cannot assess this client" and "this client is fine" must never look the
    same on screen.
    """
    ranked: List[TriageQueueItem] = Field(default_factory=list)
    unranked: List[TriageQueueItem] = Field(default_factory=list)
    total: int = 0
    ranked_count: int = 0
    unranked_count: int = 0


class BatchRunResponse(BaseModel):
    id: uuid.UUID
    scope: str
    investor_count: int
    completed_count: int
    failed_count: int
    status: str
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    summary_json: dict = Field(default_factory=dict)

    model_config = {"from_attributes": True}


class BatchAnalyseRequest(BaseModel):
    scope: str = Field(
        default="my_book",
        description="my_book (the advisor's own clients) | firm (admin only)",
    )
