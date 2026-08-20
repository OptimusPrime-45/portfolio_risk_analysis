"""What-if simulator request/response (README section 15).

The action vocabulary is exactly what ``app.engine.simulator.whatif.apply_changes``
understands -- ``sell`` / ``buy`` / ``set_cash`` -- so the API cannot promise a
mutation the pure engine will not perform. Selling credits cash, buying draws
from it.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas.analysis import HealthBreakdownOut
from app.schemas.common import APIModel, ORMModel


class HoldingChange(APIModel):
    """One mutation applied to a deep copy of the context. Never persisted."""

    action: Literal["sell", "buy", "set_cash"] = "sell"
    holding_id: UUID | None = None
    instrument_id: UUID | None = None
    instrument_name: str | None = None
    isin: str | None = None
    #: Rupee amount. ``"all"`` sells the whole position; omitted means the same.
    amount: Decimal | Literal["all", "full", "*"] | None = None

    @model_validator(mode="after")
    def _target_present(self) -> "HoldingChange":
        if self.action in {"sell", "buy"} and not (
            self.holding_id or self.instrument_id or self.instrument_name or self.isin
        ):
            raise ValueError("sell/buy changes must identify a holding in the portfolio")
        if self.action == "set_cash" and self.amount is None:
            raise ValueError("set_cash requires an amount")
        return self

    def to_engine(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"action": self.action}
        if self.holding_id is not None:
            payload["holding_id"] = str(self.holding_id)
        if self.instrument_id is not None:
            payload["instrument_id"] = str(self.instrument_id)
        if self.instrument_name:
            payload["instrument_name"] = self.instrument_name
        if self.isin:
            payload["isin"] = self.isin
        if self.amount is not None:
            payload["amount"] = self.amount
        return payload


class SimulationRequest(APIModel):
    portfolio_id: UUID
    snapshot_id: UUID | None = None
    name: str = Field(default="What-if", max_length=200)
    changes: list[HoldingChange] = Field(default_factory=list)
    is_saved: bool = False


class SimulationInsightOut(APIModel):
    rule_code: str
    insight_fingerprint: str
    title: str
    dimension: str
    dimension_value: str
    severity: str
    observed_value: Decimal
    threshold_value: Decimal
    affected_amount: Decimal
    priority_score: Decimal
    explanation_text: str
    suggested_action: str


class SimulationDeltaOut(APIModel):
    insight_fingerprint: str
    rule_code: str
    dimension_value: str
    change: str  # resolved | added | severity_changed | unchanged
    severity_before: str | None = None
    severity_after: str | None = None
    affected_before: Decimal | None = None
    affected_after: Decimal | None = None


class SimulationOut(ORMModel):
    id: UUID | None = None
    portfolio_id: UUID
    base_snapshot_id: UUID
    name: str
    is_saved: bool = False
    created_at: datetime | None = None
    health_score_before: Decimal | None = None
    health_score_after: Decimal | None = None
    health_before: HealthBreakdownOut | None = None
    health_after: HealthBreakdownOut | None = None
    input_changes_json: dict[str, Any] = Field(default_factory=dict)
    metrics_before: dict[str, Any] = Field(default_factory=dict)
    metrics_after: dict[str, Any] = Field(default_factory=dict)
    insights_before: list[SimulationInsightOut] = Field(default_factory=list)
    insights_after: list[SimulationInsightOut] = Field(default_factory=list)
    deltas: list[SimulationDeltaOut] = Field(default_factory=list)
    total_amount_at_risk_before: Decimal = Decimal("0")
    total_amount_at_risk_after: Decimal = Decimal("0")
    summary: str = ""
